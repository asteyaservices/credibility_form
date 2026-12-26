"""MySQL access. Every query uses parameters (%s), never string formatting of user values."""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import queue
import re
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


# Other spellings people use in the Secrets box (e.g. Streamlit's [connections.mysql] style) -> our names
_ALIASES = {"HOST": "MYSQL_HOST", "PORT": "MYSQL_PORT", "DATABASE": "MYSQL_DATABASE", "DB": "MYSQL_DATABASE",
            "USER": "MYSQL_USER", "USERNAME": "MYSQL_USER", "PASSWORD": "MYSQL_PASSWORD"}
_secrets_note = ""  # what was found in st.secrets, shown when settings are missing (names only, never values)
_NO_SECRETS = ("No secrets found. If you added some, check the format: each line like "
               'MYSQL_HOST = "value", with text in double quotes.')


def _load_streamlit_secrets() -> None:
    """On Streamlit Community Cloud there is no .env: settings come from the app's Secrets box
    (st.secrets). Copy them into the environment so os.getenv finds them. Accepts top-level keys
    (MYSQL_HOST = "...") and keys inside a section ([mysql] or [connections.mysql]), any case.
    A value already set (from .env or the real environment) wins."""
    global _secrets_note
    try:
        import streamlit as st
        found: list[str] = []

        def take(prefix: str, mapping) -> None:
            for key, value in mapping.items():
                if hasattr(value, "items"):  # a [section]: only [mysql] and [connections.mysql] hold our settings
                    if f"{prefix}{key}".lower() in ("mysql", "connections", "connections.mysql"):
                        take(f"{prefix}{key}.", value)
                    continue
                if prefix.lower() == "connections.":  # loose keys under [connections] are not ours
                    continue
                found.append(prefix + key)
                name = key.upper()
                name = _ALIASES.get(name, name)
                if isinstance(value, (str, int, float)) and not os.getenv(name):
                    os.environ[name] = str(value).strip()

        take("", st.secrets)
        _secrets_note = (f"Secrets found: {', '.join(found)}." if found else _NO_SECRETS)
    except FileNotFoundError:
        _secrets_note = _NO_SECRETS
    except Exception as e:  # noqa: BLE001 - e.g. the Secrets text is not valid TOML
        _secrets_note = (f"The Secrets could not be read ({type(e).__name__}). Check the format: "
                         'each line like MYSQL_HOST = "value", text in double quotes.')


_load_streamlit_secrets()

# Engine profile keys <-> profiles table columns
PROFILE_COLUMNS = {"legal": "legal_form", "employees": "employees", "fc": "foreign_contribution",
                   "gst": "gst_above_limit", "adviser": "adviser"}


class EmailTaken(Exception):
    pass


def config_problem() -> str | None:
    """A message if .env is missing required settings, otherwise None."""
    missing = [k for k in ("MYSQL_HOST", "MYSQL_DATABASE", "MYSQL_USER") if not os.getenv(k)]
    if missing:
        return ("Missing " + ", ".join(missing) + ". Locally: copy .env.example to .env and fill them in. "
                "On Streamlit Community Cloud: add them under the app's Settings → Secrets. Then restart the app. "
                + _secrets_note)
    return None


def _ssl_options() -> dict | None:
    """TLS to MySQL when the database is on another machine: set MYSQL_SSL_CA to the server's CA file
    (the certificate is then checked). Not needed when MySQL runs on the same server (localhost)."""
    ca = os.getenv("MYSQL_SSL_CA")
    return {"ca": ca, "check_hostname": True} if ca else None


def _utc_offset() -> str:
    """The app's own UTC offset as MySQL wants it, e.g. '+05:30' (from TZ in the service file)."""
    z = datetime.now().astimezone().strftime("%z")
    return f"{z[:3]}:{z[3:]}"


def _connect():
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=os.getenv("MYSQL_DATABASE"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
        connect_timeout=10,
        # Without these a stalled MySQL leaves a page (or start-up) waiting for ever: PyMySQL's default
        # read timeout is none. A row lock held elsewhere gives up after 10 s instead of MySQL's 50 s.
        read_timeout=30,
        write_timeout=30,
        # Same clock as the app: CURRENT_TIMESTAMP defaults then match the times the app writes itself.
        init_command=f"SET SESSION innodb_lock_wait_timeout = 10, time_zone = '{_utc_offset()}'",
        ssl=_ssl_options(),
    )


# ---------- Connection pool ----------
# Opening a MySQL connection costs several network round trips (TCP + handshake + login), which is
# most of the wait when the database is far from the app server. Connections are kept and reused.
# Each one is used by a single thread at a time (taken out of the pool while in use).
_POOL_SIZE = 8
_IDLE_CHECK_SECONDS = 30  # a connection idle longer than this is pinged before reuse
_pool: queue.LifoQueue = queue.LifoQueue(maxsize=_POOL_SIZE)
_BROKEN = (pymysql.err.OperationalError, pymysql.err.InterfaceError, OSError)
log = logging.getLogger(__name__)


def _close(conn) -> None:
    try:
        conn.close()
    except Exception:  # noqa: BLE001 - already broken
        pass


def _acquire():
    while True:
        try:
            conn, last_used = _pool.get_nowait()
        except queue.Empty:
            return _connect()
        if time.monotonic() - last_used < _IDLE_CHECK_SECONDS:
            return conn
        try:
            conn.ping(reconnect=False)  # dropped by the server or network while idle?
            return conn
        except Exception:  # noqa: BLE001
            _close(conn)


def _drain() -> None:
    """One connection failed: after a MySQL restart all pooled ones are dead, so close them all now rather
    than let each fail one more page action."""
    while True:
        try:
            conn, _ = _pool.get_nowait()
        except queue.Empty:
            return
        _close(conn)


def _release(conn, broken: bool) -> None:
    if broken:
        _close(conn)
        return
    try:
        _pool.put_nowait((conn, time.monotonic()))
    except queue.Full:
        _close(conn)


@contextmanager
def cursor():
    """A pooled connection in autocommit mode. A connection that failed is closed, not reused."""
    conn = _acquire()
    broken = False
    try:
        with conn.cursor() as cur:
            yield cur
    except _BROKEN:
        broken = True
        _drain()
        raise
    finally:
        _release(conn, broken)


@contextmanager
def transaction():
    conn = _acquire()
    broken = False
    try:
        conn.begin()
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception as e:
        broken = isinstance(e, _BROKEN)
        if broken:
            _drain()
        else:
            conn.rollback()
        raise
    finally:
        _release(conn, broken)


# ---------- Background writer for autosave ----------
# Each answer click used to wait for MySQL before the page could update. Saves now go into a queue and
# worker threads write them. Each user always goes to the same worker (user_id % _WRITERS), so two quick
# saves of the same answer land in the order they were made, while one user's stuck save (a row lock held
# elsewhere) cannot hold up everyone else's. flush() waits until everything queued is written; call it
# before reading answers back (Submit). A failed write is kept per user and shown once.
_WRITERS = 4
_queues: list[queue.Queue] = [queue.Queue() for _ in range(_WRITERS)]
_write_errors: dict[int, str] = {}
_writer_lock = threading.Lock()
_writer_threads: list[threading.Thread | None] = [None] * _WRITERS
_RETRY_CODES = {1205, 1213}  # lock wait timeout, deadlock: worth one more try


def _writer(q: queue.Queue) -> None:
    while True:
        user_id, fn, args = q.get()
        try:
            for attempt in (1, 2):  # one retry on a dropped connection, a lock wait timeout or a deadlock
                try:
                    fn(*args)
                    break
                except _BROKEN as e:
                    code = e.args[0] if e.args else None
                    if attempt == 2:
                        raise
                    if code in _RETRY_CODES:
                        time.sleep(0.5)
        except Exception as e:  # noqa: BLE001 - keep the worker alive, tell the user later
            log.exception("Autosave failed")
            _write_errors[user_id] = str(e)
        finally:
            q.task_done()


def _queue_write(user_id: int, fn, *args) -> None:
    i = int(user_id) % _WRITERS
    with _writer_lock:
        t = _writer_threads[i]
        if t is None or not t.is_alive():
            t = _writer_threads[i] = threading.Thread(target=_writer, args=(_queues[i],),
                                                      name=f"db-autosave-{i}", daemon=True)
            t.start()
    _queues[i].put((user_id, fn, args))


def flush() -> None:
    """Wait until every queued autosave is written."""
    for q in _queues:
        q.join()


atexit.register(flush)  # a restart (systemctl restart) writes what is still queued instead of losing it


def take_write_error(user_id: int) -> str | None:
    """The last autosave error for this user, if any (cleared once read)."""
    return _write_errors.pop(user_id, None)


def schema_statements() -> list[str]:
    """schema.sql split into statements. Comments are removed first, whole-line and end-of-line,
    so a ';' inside a comment cannot cut a statement in two. (schema.sql has no '--' or ';'
    inside quoted strings, which this simple split relies on.)"""
    lines = []
    for ln in (ROOT / "schema.sql").read_text(encoding="utf-8").splitlines():
        code = ln.split("--", 1)[0].rstrip()
        if code.strip():
            lines.append(code)
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def ensure_schema() -> None:
    """Create missing tables from schema.sql (skips CREATE DATABASE / USE).

    Every statement is CREATE TABLE IF NOT EXISTS, so this is safe to run any number of times and
    never alters or drops an existing table."""
    with cursor() as cur:
        # Create only the tables that are missing: MySQL checks the CREATE and REFERENCES rights even for
        # CREATE TABLE IF NOT EXISTS on a table that exists, so a complete database then needs no DDL rights.
        cur.execute("SELECT table_name AS t FROM information_schema.tables WHERE table_schema = DATABASE()")
        tables = {r["t"].lower() for r in cur.fetchall()}
        for s in schema_statements():
            if s.upper().startswith(("CREATE DATABASE", "USE ")):
                continue
            m = re.match(r"CREATE TABLE IF NOT EXISTS (\w+)", s, re.I)
            if m and m.group(1).lower() in tables:
                continue
            cur.execute(s)
        # Columns added after the first release: CREATE TABLE IF NOT EXISTS skips an existing table,
        # so add each missing one here (only ever adds; never changes or drops a column).
        cur.execute("SELECT column_name AS c FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND table_name = 'users'")
        have = {r["c"] for r in cur.fetchall()}
        for name, ddl in _NEW_USER_COLUMNS:
            if name not in have:
                cur.execute(f"ALTER TABLE users ADD COLUMN {ddl}")
        # The Expert-Guided Assessment is a fourth form: widen the form column where it is missing
        # (adding a value to the end of an ENUM keeps every existing row as it is).
        cur.execute("SELECT table_name AS t, column_type AS c FROM information_schema.columns "
                    "WHERE table_schema = DATABASE() AND column_name = 'form' "
                    "AND table_name IN ('answers', 'answer_details', 'submissions', 'plan_items')")
        for r in cur.fetchall():
            if "'guided'" not in r["c"]:
                cur.execute(f"ALTER TABLE {r['t']} MODIFY COLUMN form "
                            "ENUM('first','quick','detailed','guided') NOT NULL")
    migrate_v18_fields()
    backfill_consents()


def migrate_v18_fields() -> int:
    """Move key details saved before v1.8 to their v1.8 field keys (scoring.V18_FIELD_MOVES), in one
    transaction. Safe to run any number of times: rows already in the v1.8 layout are left alone.
    Returns the number of parameters moved."""
    import scoring  # local import: db is imported before scoring by some tools

    ids = list(scoring.V18_FIELD_MOVES)
    marks = ", ".join(["%s"] * len(ids))
    # First a plain read (no locks): on every start after the first, nothing needs moving, and the locked
    # transaction below would hold up autosaves on these parameters for nothing.
    with cursor() as cur:
        cur.execute(f"SELECT user_id, form, question_id, field_key, value FROM answer_details "
                    f"WHERE question_id IN ({marks})", ids)
        seen: dict[tuple, dict] = {}
        for r in cur.fetchall():
            seen.setdefault((r["user_id"], r["form"], r["question_id"]), {})[r["field_key"]] = r["value"] or ""
    if all(scoring.upgrade_info(qid, info) is info for (_, _, qid), info in seen.items()):
        return 0
    with transaction() as cur:
        cur.execute(f"SELECT user_id, form, question_id, field_key, value FROM answer_details "
                    f"WHERE question_id IN ({marks}) FOR UPDATE", ids)
        grouped: dict[tuple, dict] = {}
        for r in cur.fetchall():
            grouped.setdefault((r["user_id"], r["form"], r["question_id"]), {})[r["field_key"]] = r["value"] or ""
        moved = 0
        for (uid, form, qid), info in grouped.items():
            new = scoring.upgrade_info(qid, info)
            if new is info:
                continue
            cur.execute("DELETE FROM answer_details WHERE user_id = %s AND form = %s AND question_id = %s",
                        (uid, form, qid))
            for k, v in new.items():
                cur.execute("INSERT INTO answer_details (user_id, form, question_id, field_key, value) "
                            "VALUES (%s, %s, %s, %s, %s)", (uid, form, qid, k, v or None))
            moved += 1
    if moved:
        log.info("Moved key details of %d parameter answers to the v1.8 layout", moved)
    return moved


_NEW_USER_COLUMNS = [
    ("active", "active TINYINT(1) NOT NULL DEFAULT 1 AFTER role"),
    ("must_change_password", "must_change_password TINYINT(1) NOT NULL DEFAULT 0 AFTER active"),
    ("last_login_at", "last_login_at DATETIME NULL AFTER must_change_password"),
    ("email_verified_at", "email_verified_at DATETIME NULL AFTER last_login_at"),
]


# ---------- Users ----------

def create_user(name: str, email: str, phone: str, org: str, password_hash: str,
                consent: dict | None = None) -> int:
    """Create the account and, in the same transaction, its consent record (privacy.record(...)),
    so there is never an account without proof of consent."""
    now = datetime.now()
    try:
        with transaction() as cur:
            cur.execute(
                "INSERT INTO users (name, email, phone, org_name, password_hash, consent_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (name, email, phone, org, password_hash, now))
            uid = cur.lastrowid
            if consent:
                _consent(cur, uid, email, consent, "given", now)
            return uid
    except pymysql.err.IntegrityError as e:
        raise EmailTaken from e


def _consent(cur, user_id: int | None, email: str, c: dict, action: str, when=None) -> None:
    """One consents row. c: privacy.record(...) (purpose, notice_version, notice_sha256, consent_text, source)."""
    import privacy  # local import: privacy has no dependencies, but keep db importable on its own

    cur.execute("INSERT INTO consents (user_id, email_sha256, purpose, action, notice_version, notice_sha256, "
                "consent_text, source, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (user_id, privacy.email_sha256(email), c["purpose"], action, c["notice_version"],
                 c.get("notice_sha256"), (c.get("consent_text") or None) and c["consent_text"][:1000],
                 c["source"][:30], when or datetime.now()))


def consents(user_id: int) -> list[dict]:
    """This person's consent records, oldest first."""
    with cursor() as cur:
        cur.execute("SELECT purpose, action, notice_version, consent_text, source, created_at FROM consents "
                    "WHERE user_id = %s ORDER BY id", (user_id,))
        return list(cur.fetchall())


def backfill_consents() -> int:
    """Accounts and Expert-Guided requests made before the consents table existed get one record each,
    dated when consent was given then (users.consent_at, assist_requests.asked_at), marked
    before_records with notice version 'before-records' (the exact text shown then was not kept).
    Safe to run any number of times."""
    with cursor() as cur:
        n = cur.execute(
            "INSERT INTO consents (user_id, email_sha256, purpose, action, notice_version, source, created_at) "
            "SELECT u.id, SHA2(LOWER(TRIM(u.email)), 256), 'account', 'given', 'before-records', 'before_records', "
            "u.consent_at FROM users u WHERE NOT EXISTS "
            "(SELECT 1 FROM consents c WHERE c.user_id = u.id AND c.purpose = 'account')")
        n += cur.execute(
            "INSERT INTO consents (user_id, email_sha256, purpose, action, notice_version, source, created_at) "
            "SELECT u.id, SHA2(LOWER(TRIM(u.email)), 256), 'expert_guided', 'given', 'before-records', "
            "'before_records', MIN(r.asked_at) FROM assist_requests r JOIN users u ON u.id = r.user_id "
            "WHERE NOT EXISTS (SELECT 1 FROM consents c WHERE c.user_id = u.id AND c.purpose = 'expert_guided') "
            "GROUP BY u.id, u.email")
    if n:
        log.info("Recorded %d consents given before consent records were kept", n)
    return n


def get_user_by_email(email: str) -> dict | None:
    with cursor() as cur:
        cur.execute("SELECT * FROM users WHERE email = %s", (email,))
        return cur.fetchone()


def get_user(user_id: int) -> dict | None:
    with cursor() as cur:
        cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()


def update_password(user_id: int, password_hash: str) -> None:
    """The user's own new password (also clears "must choose a new password")."""
    with cursor() as cur:
        cur.execute("UPDATE users SET password_hash = %s, must_change_password = 0 WHERE id = %s",
                    (password_hash, user_id))


def email_verified(user_id: int) -> bool:
    with cursor() as cur:
        cur.execute("SELECT email_verified_at FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
    return bool(row and row["email_verified_at"])


def mark_email_verified(user_id: int) -> None:
    with cursor() as cur:
        cur.execute("UPDATE users SET email_verified_at = %s WHERE id = %s", (datetime.now(), user_id))


def mark_login(user_id: int) -> None:
    with cursor() as cur:
        cur.execute("UPDATE users SET last_login_at = %s WHERE id = %s", (datetime.now(), user_id))


def user_status(user_id: int, token: str | None = None) -> dict | None:
    """What can change while someone is signed in: role, active, must_change_password, and (with this
    browser's sign-in token) session_ok: whether that sign-in still exists. A password change and
    "Sign out everywhere" delete sign-ins, and an open tab must notice."""
    with cursor() as cur:
        cur.execute("SELECT role, active, must_change_password, EXISTS(SELECT 1 FROM login_sessions s "
                    "WHERE s.token_hash = %s AND s.user_id = u.id AND s.expires_at > %s) AS session_ok "
                    "FROM users u WHERE u.id = %s",
                    (_token_hash(token) if token else "", datetime.now(), user_id))
        row = cur.fetchone()
    if row:
        # MySQL returns EXISTS as 0/1, and callers test `is False`: make it a real bool (None: nothing to check,
        # signed in without a stored sign-in)
        row["session_ok"] = bool(row["session_ok"]) if token else None
    return row


# ---------- Sign-in sessions (stay signed in across a page refresh) ----------

SESSION_DAYS = 30


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: int) -> str:
    """A new random sign-in token for the browser cookie. Only its hash is stored."""
    token = secrets.token_urlsafe(32)
    with cursor() as cur:
        cur.execute("DELETE FROM login_sessions WHERE expires_at < %s", (datetime.now(),))  # tidy old ones
        cur.execute("INSERT INTO login_sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                    (_token_hash(token), user_id, datetime.now() + timedelta(days=SESSION_DAYS)))
    return token


def session_user(token: str) -> dict | None:
    """The user a sign-in token belongs to, or None if it is unknown or expired."""
    if not token or len(token) > 100:
        return None
    with cursor() as cur:
        cur.execute("SELECT u.* FROM login_sessions s JOIN users u ON u.id = s.user_id "
                    "WHERE s.token_hash = %s AND s.expires_at > %s AND u.active = 1",
                    (_token_hash(token), datetime.now()))
        return cur.fetchone()


def delete_session(token: str) -> None:
    if token:
        with cursor() as cur:
            cur.execute("DELETE FROM login_sessions WHERE token_hash = %s", (_token_hash(token),))


def delete_other_sessions(user_id: int, keep_token: str | None) -> None:
    """Sign out every other browser (used after a password change)."""
    with cursor() as cur:
        cur.execute("DELETE FROM login_sessions WHERE user_id = %s AND token_hash <> %s",
                    (user_id, _token_hash(keep_token or "")))


# ---------- Profile ----------

def get_profile(user_id: int) -> dict:
    with cursor() as cur:
        cur.execute("SELECT * FROM profiles WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
    return {k: row[c] for k, c in PROFILE_COLUMNS.items()} if row else {}


def save_profile(user_id: int, p: dict) -> None:
    cols = list(PROFILE_COLUMNS.values())
    with cursor() as cur:
        cur.execute(
            f"INSERT INTO profiles (user_id, {', '.join(cols)}) VALUES (%s, {', '.join(['%s'] * len(cols))}) "
            f"ON DUPLICATE KEY UPDATE {', '.join(f'{c} = VALUES({c})' for c in cols)}",
            (user_id, *[p[k] for k in PROFILE_COLUMNS]))


# ---------- Answers ----------

def load_answers(user_id: int, form: str) -> dict:
    """{question_id: {"status", "naReason", "link", "info": {field_key: value}}}"""
    out: dict[str, dict] = {}
    with cursor() as cur:
        cur.execute("SELECT question_id, status, na_reason, link FROM answers WHERE user_id = %s AND form = %s",
                    (user_id, form))
        for r in cur.fetchall():
            out[r["question_id"]] = {"status": r["status"], "naReason": r["na_reason"] or "",
                                     "link": r["link"] or "", "info": {}}
        cur.execute("SELECT question_id, field_key, value FROM answer_details WHERE user_id = %s AND form = %s",
                    (user_id, form))
        for r in cur.fetchall():
            a = out.setdefault(r["question_id"], {"status": None, "naReason": "", "link": "", "info": {}})
            a["info"][r["field_key"]] = r["value"] or ""
    return out


def save_answer(user_id: int, form: str, qid: str, a: dict) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO answers (user_id, form, question_id, status, na_reason, link) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE status = VALUES(status), na_reason = VALUES(na_reason), link = VALUES(link)",
            (user_id, form, qid, a.get("status"), a.get("naReason") or None, a.get("link") or None))


def save_detail(user_id: int, form: str, qid: str, key: str, value: str) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO answer_details (user_id, form, question_id, field_key, value) VALUES (%s, %s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE value = VALUES(value)",
            (user_id, form, qid, key, value or None))


def save_answer_later(user_id: int, form: str, qid: str, a: dict) -> None:
    """Queue save_answer. Copies the values now, so later edits to `a` cannot change this save."""
    snapshot = {"status": a.get("status"), "naReason": a.get("naReason"), "link": a.get("link")}
    _queue_write(user_id, save_answer, user_id, form, qid, snapshot)


def save_detail_later(user_id: int, form: str, qid: str, key: str, value: str) -> None:
    _queue_write(user_id, save_detail, user_id, form, qid, key, value)


def forms_started(user_id: int) -> set[str]:
    with cursor() as cur:
        cur.execute("SELECT DISTINCT form FROM answers WHERE user_id = %s AND status IS NOT NULL", (user_id,))
        return {r["form"] for r in cur.fetchall()}


# ---------- Submissions ----------

def save_submission(user_id: int, form: str, result: dict, questions: int, snapshot: dict | None = None) -> int:
    """Keep a new submission (never overwrites an earlier one). snapshot: the answers and profile it was scored on."""
    with transaction() as cur:
        cur.execute(
            "INSERT INTO submissions (user_id, form, overall, band, questions, gaps_count) VALUES (%s, %s, %s, %s, %s, %s)",
            (user_id, form, result["overall"], result["band"], questions, len(result["gaps"])))
        sid = cur.lastrowid
        if snapshot is not None:
            cur.execute("INSERT INTO submission_snapshots (submission_id, snapshot) VALUES (%s, %s)",
                        (sid, json.dumps(snapshot, ensure_ascii=False, default=str)))
        if result["modules"]:
            cur.executemany(
                "INSERT INTO module_scores (submission_id, module_id, module_name, applicable, met, percent) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                [(sid, m["id"], m["name"], m["applicable"], m["met"], m["percent"]) for m in result["modules"]])
        if result["gaps"]:
            cur.executemany(
                "INSERT INTO gaps (submission_id, question_id, module_id, reason, proof_failed) VALUES (%s, %s, %s, %s, %s)",
                [(sid, g["id"], g["module"], g["reason"], int(g["proofFailed"])) for g in result["gaps"]])
    return sid


# Submission columns for listings
_SUB_COLS = "id, user_id, form, overall, band, questions, gaps_count, submitted_at"


def user_submissions(user_id: int, form: str | None = None) -> list[dict]:
    """Newest first."""
    with cursor() as cur:
        if form:
            cur.execute(f"SELECT {_SUB_COLS} FROM submissions WHERE user_id = %s AND form = %s ORDER BY id DESC", (user_id, form))
        else:
            cur.execute(f"SELECT {_SUB_COLS} FROM submissions WHERE user_id = %s ORDER BY id DESC", (user_id,))
        return list(cur.fetchall())


def submission_modules(submission_id: int) -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT * FROM module_scores WHERE submission_id = %s ORDER BY id", (submission_id,))
        return list(cur.fetchall())


def submission_snapshot(user_id: int, submission_id: int) -> dict | None:
    """The answers a submission was scored on, only if this user owns it (None for another user's
    submission, or one saved before copies were kept)."""
    with cursor() as cur:
        cur.execute("SELECT p.snapshot FROM submission_snapshots p JOIN submissions s ON s.id = p.submission_id "
                    "WHERE p.submission_id = %s AND s.user_id = %s", (submission_id, user_id))
        row = cur.fetchone()
    return json.loads(row["snapshot"]) if row and row["snapshot"] else None


def load_plan(user_id: int, form: str) -> dict[str, dict]:
    """{question_id: {"quarter", "owner", "progress"}} for one user and form."""
    with cursor() as cur:
        cur.execute("SELECT question_id, quarter, owner, progress FROM plan_items WHERE user_id = %s AND form = %s",
                    (user_id, form))
        return {r["question_id"]: {"quarter": int(r["quarter"]), "owner": r["owner"], "progress": r["progress"]}
                for r in cur.fetchall()}


def save_plan_item(user_id: int, form: str, question_id: str, quarter: int, owner: str, progress: str) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO plan_items (user_id, form, question_id, quarter, owner, progress) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON DUPLICATE KEY UPDATE quarter = VALUES(quarter), owner = VALUES(owner), progress = VALUES(progress)",
            (user_id, form, question_id, quarter, owner[:100], progress))


def submission_gaps(submission_id: int) -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT * FROM gaps WHERE submission_id = %s ORDER BY id", (submission_id,))
        return list(cur.fetchall())


# ---------- Admin ----------

_LATEST = ("SELECT s.id, s.user_id, s.form, s.overall, s.band, s.questions, s.gaps_count, s.submitted_at FROM submissions s JOIN (SELECT MAX(id) AS id FROM submissions GROUP BY user_id, form) l "
           "ON s.id = l.id")


def admin_users() -> list[dict]:
    with cursor() as cur:
        cur.execute(
            "SELECT u.id, u.name, u.email, u.phone, u.org_name, u.role, u.active, u.must_change_password, "
            "u.last_login_at, u.created_at, "
            "p.legal_form, p.employees, p.foreign_contribution FROM users u "
            "LEFT JOIN profiles p ON p.user_id = u.id ORDER BY u.created_at DESC")
        return list(cur.fetchall())


def admin_latest_submissions() -> list[dict]:
    with cursor() as cur:
        cur.execute(_LATEST)
        return list(cur.fetchall())


def admin_all_submissions() -> list[dict]:
    with cursor() as cur:
        cur.execute(f"SELECT {_SUB_COLS} FROM submissions ORDER BY id")
        return list(cur.fetchall())


def admin_latest_gaps(form: str) -> list[dict]:
    """Gaps in each NGO's latest submission of one form."""
    with cursor() as cur:
        cur.execute(f"SELECT g.question_id, g.module_id, g.proof_failed, ls.user_id FROM gaps g "
                    f"JOIN ({_LATEST}) ls ON ls.id = g.submission_id WHERE ls.form = %s", (form,))
        return list(cur.fetchall())


def admin_latest_module_scores() -> list[dict]:
    with cursor() as cur:
        cur.execute(f"SELECT m.*, ls.user_id, ls.form FROM module_scores m JOIN ({_LATEST}) ls ON ls.id = m.submission_id")
        return list(cur.fetchall())


def admin_answers(user_id: int | None = None) -> list[dict]:
    """Every answer with its key details, one row per answer + field. Optionally for one NGO."""
    sql = ("SELECT u.org_name, u.email, a.form, a.question_id, a.status, a.na_reason, a.link, "
           "d.field_key, d.value, GREATEST(a.updated_at, COALESCE(d.updated_at, a.updated_at)) AS updated_at "
           "FROM answers a JOIN users u ON u.id = a.user_id "
           "LEFT JOIN answer_details d ON d.user_id = a.user_id AND d.form = a.form AND d.question_id = a.question_id")
    with cursor() as cur:
        if user_id is None:
            cur.execute(sql + " ORDER BY u.org_name, a.form, a.question_id, d.field_key")
        else:
            cur.execute(sql + " WHERE a.user_id = %s ORDER BY a.form, a.question_id, d.field_key", (user_id,))
        return list(cur.fetchall())


# ---------- Admin: managing accounts (every change is written to admin_log) ----------

def _log(cur, admin_id: int, user_id: int | None, action: str, detail: str = "") -> None:
    cur.execute("INSERT INTO admin_log (admin_id, user_id, action, detail) VALUES (%s, %s, %s, %s)",
                (admin_id, user_id, action, detail[:255]))


def admin_reset_password(admin_id: int, user_id: int, password_hash: str) -> None:
    """Set a temporary password: the user must choose a new one at sign-in. Signs them out everywhere."""
    with transaction() as cur:
        cur.execute("UPDATE users SET password_hash = %s, must_change_password = 1 WHERE id = %s",
                    (password_hash, user_id))
        cur.execute("DELETE FROM login_sessions WHERE user_id = %s", (user_id,))
        _log(cur, admin_id, user_id, "reset_password", "Temporary password set")


def admin_set_active(admin_id: int, user_id: int, active: bool) -> None:
    """Turn an account off (cannot sign in; signed out everywhere) or back on. Nothing is deleted."""
    with transaction() as cur:
        if not active:
            cur.execute("SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND active = 1 AND id <> %s FOR UPDATE",
                        (user_id,))
            others = cur.fetchone()["n"]
            cur.execute("SELECT role FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            if row and row["role"] == "admin" and others == 0:
                raise LastAdmin
        cur.execute("UPDATE users SET active = %s WHERE id = %s", (int(active), user_id))
        if not active:
            cur.execute("DELETE FROM login_sessions WHERE user_id = %s", (user_id,))
        _log(cur, admin_id, user_id, "turn_on" if active else "turn_off")


def admin_set_role(admin_id: int, user_id: int, role: str) -> None:
    if role not in ("ngo", "admin"):
        raise ValueError(role)
    with transaction() as cur:
        if role == "ngo":  # never leave the app without an active admin
            cur.execute("SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND active = 1 AND id <> %s FOR UPDATE",
                        (user_id,))
            if cur.fetchone()["n"] == 0:
                raise LastAdmin
        cur.execute("UPDATE users SET role = %s WHERE id = %s", (role, user_id))
        _log(cur, admin_id, user_id, "make_admin" if role == "admin" else "remove_admin")


def admin_sign_out_everywhere(admin_id: int, user_id: int) -> None:
    with transaction() as cur:
        cur.execute("DELETE FROM login_sessions WHERE user_id = %s", (user_id,))
        _log(cur, admin_id, user_id, "sign_out")


def admin_activity(limit: int = 300) -> list[dict]:
    """Newest first: when, which admin, what, for whom."""
    with cursor() as cur:
        cur.execute("SELECT l.created_at, a.name AS admin, a.email AS admin_email, l.action, l.detail, "
                    "u.org_name, u.email FROM admin_log l JOIN users a ON a.id = l.admin_id "
                    "LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT %s", (limit,))
        return list(cur.fetchall())


class LastAdmin(Exception):
    """Removing this admin would leave no active admin."""


class CannotErase(Exception):
    """The account cannot be erased here (an admin, or someone whose admin actions are in the log)."""


def admin_erase_user(admin_id: int, user_id: int, notice_version: str) -> list[str]:
    """Erase an NGO account on its request (consent withdrawn): the account and everything that belongs to it
    (organisation details, answers, submissions, plans, sessions, Expert-Guided requests, documents) go,
    through ON DELETE CASCADE. Kept as proof: one 'withdrawn' consent row per purpose the person had agreed
    to (no name, email or answers; the email only as a one-way code) and an admin_log line without the
    user link. Returns the stored names of the files to delete from disk once this has committed."""
    with transaction() as cur:
        cur.execute("SELECT id, email, role FROM users WHERE id = %s FOR UPDATE", (user_id,))
        u = cur.fetchone()
        if not u:
            return []
        if u["role"] == "admin" or user_id == admin_id:
            raise CannotErase("Remove the admin role first. Your own account cannot be erased here.")
        cur.execute("SELECT 1 FROM admin_log WHERE admin_id = %s LIMIT 1", (user_id,))
        if cur.fetchone():
            raise CannotErase("This person made admin changes, which the activity log must keep. Ask a developer.")
        cur.execute("SELECT DISTINCT purpose FROM consents WHERE user_id = %s AND action = 'given'", (user_id,))
        for r in cur.fetchall():
            _consent(cur, user_id, u["email"], {"purpose": r["purpose"], "notice_version": notice_version,
                                                "source": "erasure"}, "withdrawn")
        cur.execute("SELECT stored_name FROM documents WHERE user_id = %s", (user_id,))
        files = [r["stored_name"] for r in cur.fetchall()]
        # Keep the action and time as proof, not report titles or file names (they can name the person)
        cur.execute("UPDATE admin_log SET detail = '[erased]' WHERE user_id = %s AND action <> 'erase_account'",
                    (user_id,))
        cur.execute("UPDATE admin_log SET user_id = NULL WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM users WHERE id = %s", (user_id,))  # consents.user_id becomes NULL
        _log(cur, admin_id, None, "erase_account", f"Account {user_id} erased on request ({len(files)} files)")
    return files


# ---------- Expert-Guided Assessment ----------

class SlotTaken(Exception):
    """Another organisation chose this call slot first."""


class RequestOpen(Exception):
    """This NGO already has an open request."""


def assist_latest(user_id: int) -> dict | None:
    """The NGO's latest request (any status), or None."""
    with cursor() as cur:
        cur.execute("SELECT * FROM assist_requests WHERE user_id = %s ORDER BY id DESC LIMIT 1", (user_id,))
        return cur.fetchone()


def slots_taken(day) -> list[str]:
    """Call slots on this date already chosen in an open request (by any organisation)."""
    with cursor() as cur:
        cur.execute("SELECT slot FROM assist_requests WHERE call_date = %s AND status IN ('interested', 'accepted')",
                    (day,))
        return [r["slot"] for r in cur.fetchall() if r["slot"]]


def assist_create(user_id: int, contact_by: str, call_date, slot: str | None, note: str,
                  consent: dict | None = None) -> int:
    """Submit interest, with its consent record (privacy.record(...)) in the same transaction.
    Raises RequestOpen if one is already open, SlotTaken if the call slot went meanwhile.

    Two submissions at the same moment can deadlock on the locks of the checks below (MySQL error 1213),
    even for different slots. MySQL then rolls one back: run it again, and its checks now see the other
    request, so the person gets "slot taken" or "already open" instead of an error page."""
    for attempt in range(3):
        try:
            return _assist_create(user_id, contact_by, call_date, slot, note, consent)
        except pymysql.err.OperationalError as e:
            if e.args[0] != 1213 or attempt == 2:
                raise
            time.sleep(0.2 * (attempt + 1))


def _assist_create(user_id: int, contact_by: str, call_date, slot: str | None, note: str,
                   consent: dict | None) -> int:
    with transaction() as cur:
        cur.execute("SELECT id FROM assist_requests WHERE user_id = %s AND status IN ('interested', 'accepted') "
                    "FOR UPDATE", (user_id,))
        if cur.fetchone():
            raise RequestOpen
        if contact_by == "Phone":
            cur.execute("SELECT id FROM assist_requests WHERE call_date = %s AND slot = %s "
                        "AND status IN ('interested', 'accepted') FOR UPDATE", (call_date, slot))
            if cur.fetchone():
                raise SlotTaken
        cur.execute("INSERT INTO assist_requests (user_id, contact_by, call_date, slot, note) VALUES (%s, %s, %s, %s, %s)",
                    (user_id, contact_by, call_date if contact_by == "Phone" else None,
                     slot if contact_by == "Phone" else None, (note or "")[:1000]))
        rid = cur.lastrowid
        if consent:
            cur.execute("SELECT email FROM users WHERE id = %s", (user_id,))
            _consent(cur, user_id, cur.fetchone()["email"], consent, "given")
        return rid


def admin_assist_requests() -> list[dict]:
    """Every request, newest first, with the organisation's contact details."""
    with cursor() as cur:
        cur.execute("SELECT r.*, u.org_name, u.name, u.email, u.phone FROM assist_requests r "
                    "JOIN users u ON u.id = r.user_id ORDER BY r.id DESC")
        return list(cur.fetchall())


def admin_assist_set_status(admin_id: int, request_id: int, status: str) -> dict:
    """Accept or close a request. Accepting carries the NGO's Detailed diagnostic answers over to the
    Expert-Guided Assessment, unless it already has answers of its own (a second engagement keeps them).
    Returns {"changed": the status changed, "copied": Detailed answers were carried over}."""
    if status not in ("accepted", "closed"):
        raise ValueError(status)
    with transaction() as cur:
        cur.execute("SELECT user_id, status FROM assist_requests WHERE id = %s FOR UPDATE", (request_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError("no such request")
        allowed_from = ("interested",) if status == "accepted" else ("interested", "accepted")
        if row["status"] not in allowed_from:  # e.g. two admins clicked at once: nothing to do
            return {"changed": False, "copied": False}
        copied = False
        uid = row["user_id"]
        cur.execute("UPDATE assist_requests SET status = %s WHERE id = %s", (status, request_id))
        if status == "accepted":
            cur.execute("SELECT COUNT(*) AS n FROM answers WHERE user_id = %s AND form = 'guided'", (uid,))
            if cur.fetchone()["n"] == 0:
                cur.execute("INSERT INTO answers (user_id, form, question_id, status, na_reason, link) "
                            "SELECT user_id, 'guided', question_id, status, na_reason, link FROM answers "
                            "WHERE user_id = %s AND form = 'detailed'", (uid,))
                copied = True
                # IGNORE: guided key details can exist without guided answers; one would block the copy
                cur.execute("INSERT IGNORE INTO answer_details (user_id, form, question_id, field_key, value) "
                            "SELECT user_id, 'guided', question_id, field_key, value FROM answer_details "
                            "WHERE user_id = %s AND form = 'detailed'", (uid,))
        _log(cur, admin_id, uid, f"guided_{status}", f"Expert-Guided request {request_id}")
        return {"changed": True, "copied": copied}


def documents(user_id: int, kind: str) -> list[dict]:
    """The NGO's uploads ("upload") or Asteya's reports ("report"), oldest first."""
    with cursor() as cur:
        cur.execute("SELECT id, user_id, kind, ref, name, size, stored_name, created_at FROM documents "
                    "WHERE user_id = %s AND kind = %s ORDER BY id", (user_id, kind))
        return list(cur.fetchall())


def document_add(user_id: int, kind: str, ref: str, name: str, size: int, stored_name: str, added_by: int) -> int:
    with transaction() as cur:
        cur.execute("INSERT INTO documents (user_id, kind, ref, name, size, stored_name, added_by) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)", (user_id, kind, ref[:120], name[:255], size, stored_name,
                                                             added_by))
        doc_id = cur.lastrowid
        if added_by != user_id:  # an admin added a report
            _log(cur, added_by, user_id, "add_report", f"{ref}: {name}"[:255])
        return doc_id


def document_get(doc_id: int, user_id: int) -> dict | None:
    """One document, only if it belongs to this user's account."""
    with cursor() as cur:
        cur.execute("SELECT * FROM documents WHERE id = %s AND user_id = %s", (doc_id, user_id))
        return cur.fetchone()


def document_delete(doc_id: int, user_id: int, by: int) -> str | None:
    """Remove the row (only if it belongs to user_id) and return its stored file name, to delete from disk."""
    with transaction() as cur:
        cur.execute("SELECT stored_name, kind, ref, name FROM documents WHERE id = %s AND user_id = %s FOR UPDATE",
                    (doc_id, user_id))
        row = cur.fetchone()
        if not row:
            return None
        cur.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
        if by != user_id:
            _log(cur, by, user_id, "remove_report" if row["kind"] == "report" else "remove_upload",
                 f"{row['ref']}: {row['name']}"[:255])
        return row["stored_name"]
