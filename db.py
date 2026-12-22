"""MySQL access. Every query uses parameters (%s), never string formatting of user values."""

from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime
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
    )


@contextmanager
def cursor():
    """One short-lived connection per call: simple and safe across Streamlit sessions."""
    conn = _connect()
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


@contextmanager
def transaction():
    conn = _connect()
    try:
        conn.begin()
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_schema() -> None:
    """Create missing tables from schema.sql (skips CREATE DATABASE / USE)."""
    lines = [ln for ln in (ROOT / "schema.sql").read_text(encoding="utf-8").splitlines()
             if not ln.strip().startswith("--")]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    with cursor() as cur:
        for s in statements:
            if s.upper().startswith(("CREATE DATABASE", "USE ")):
                continue
            cur.execute(s)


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
    with cursor() as cur:
        cur.execute("UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, user_id))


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


def forms_started(user_id: int) -> set[str]:
    with cursor() as cur:
        cur.execute("SELECT DISTINCT form FROM answers WHERE user_id = %s AND status IS NOT NULL", (user_id,))
        return {r["form"] for r in cur.fetchall()}


# ---------- Submissions ----------

def save_submission(user_id: int, form: str, result: dict, questions: int) -> int:
    with transaction() as cur:
        cur.execute(
            "INSERT INTO submissions (user_id, form, overall, band, questions, gaps_count) VALUES (%s, %s, %s, %s, %s, %s)",
            (user_id, form, result["overall"], result["band"], questions, len(result["gaps"])))
        sid = cur.lastrowid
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


def user_submissions(user_id: int, form: str | None = None) -> list[dict]:
    """Newest first."""
    with cursor() as cur:
        if form:
            cur.execute("SELECT * FROM submissions WHERE user_id = %s AND form = %s ORDER BY id DESC", (user_id, form))
        else:
            cur.execute("SELECT * FROM submissions WHERE user_id = %s ORDER BY id DESC", (user_id,))
        return list(cur.fetchall())


def submission_modules(submission_id: int) -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT * FROM module_scores WHERE submission_id = %s ORDER BY id", (submission_id,))
        return list(cur.fetchall())


def submission_gaps(submission_id: int) -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT * FROM gaps WHERE submission_id = %s ORDER BY id", (submission_id,))
        return list(cur.fetchall())


# ---------- Admin ----------

_LATEST = ("SELECT s.* FROM submissions s JOIN (SELECT MAX(id) AS id FROM submissions GROUP BY user_id, form) l "
           "ON s.id = l.id")


def admin_users() -> list[dict]:
    with cursor() as cur:
        cur.execute(
            "SELECT u.id, u.name, u.email, u.phone, u.org_name, u.role, u.created_at, "
            "p.legal_form, p.employees, p.foreign_contribution FROM users u "
            "LEFT JOIN profiles p ON p.user_id = u.id ORDER BY u.created_at DESC")
        return list(cur.fetchall())


def admin_latest_submissions() -> list[dict]:
    with cursor() as cur:
        cur.execute(_LATEST)
        return list(cur.fetchall())


def admin_all_submissions() -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT * FROM submissions ORDER BY id")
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
