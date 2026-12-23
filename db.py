"""MySQL access. Every query uses parameters (%s), never string formatting of user values."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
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
                if hasattr(value, "items"):  # a [section]
                    take(f"{prefix}{key}.", value)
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
        if not broken:
            conn.rollback()
        raise
    finally:
        _release(conn, broken)


# ---------- Background writer for autosave ----------
# Each answer click used to wait for MySQL before the page could update. Saves now go into a queue
# and one worker thread writes them in order (one worker, so two quick saves of the same answer
# always land in the order they were made). flush() waits until everything queued is written;
# call it before reading answers back (Submit). A failed write is kept per user and shown once.
_writes: queue.Queue = queue.Queue()
_write_errors: dict[int, str] = {}
_writer_lock = threading.Lock()
_writer_thread: threading.Thread | None = None


def _writer() -> None:
    while True:
        user_id, fn, args = _writes.get()
        try:
            for attempt in (1, 2):  # one retry on a dropped connection
                try:
                    fn(*args)
                    break
                except _BROKEN:
                    if attempt == 2:
                        raise
        except Exception as e:  # noqa: BLE001 - keep the worker alive, tell the user later
            log.exception("Autosave failed")
            _write_errors[user_id] = str(e)
        finally:
            _writes.task_done()


def _queue_write(user_id: int, fn, *args) -> None:
    global _writer_thread
    with _writer_lock:
        if _writer_thread is None or not _writer_thread.is_alive():
            _writer_thread = threading.Thread(target=_writer, name="db-autosave", daemon=True)
            _writer_thread.start()
    _writes.put((user_id, fn, args))


def flush() -> None:
    """Wait until every queued autosave is written."""
    _writes.join()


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
        for s in schema_statements():
            if s.upper().startswith(("CREATE DATABASE", "USE ")):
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


_NEW_USER_COLUMNS = [
    ("active", "active TINYINT(1) NOT NULL DEFAULT 1 AFTER role"),
    ("must_change_password", "must_change_password TINYINT(1) NOT NULL DEFAULT 0 AFTER active"),
    ("last_login_at", "last_login_at DATETIME NULL AFTER must_change_password"),
]


# ---------- Users ----------

def create_user(name: str, email: str, phone: str, org: str, password_hash: str) -> int:
    try:
        with cursor() as cur:
            cur.execute(
                "INSERT INTO users (name, email, phone, org_name, password_hash, consent_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (name, email, phone, org, password_hash, datetime.now()))
            return cur.lastrowid
    except pymysql.err.IntegrityError as e:
        raise EmailTaken from e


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


def mark_login(user_id: int) -> None:
    with cursor() as cur:
        cur.execute("UPDATE users SET last_login_at = %s WHERE id = %s", (datetime.now(), user_id))


def user_status(user_id: int) -> dict | None:
    """What can change while someone is signed in: role, active, must_change_password."""
    with cursor() as cur:
        cur.execute("SELECT role, active, must_change_password FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()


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
