"""schema.sql must split into whole statements; ensure_schema runs each one on start-up."""

import importlib.util
import re

from conftest import ROOT

# Load the real db.py under another name: other test files put fake_db in sys.modules["db"].
_spec = importlib.util.spec_from_file_location("real_db", ROOT / "db.py")
db = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(db)

TABLES = {"users", "profiles", "answers", "answer_details", "submissions", "module_scores", "gaps",
          "submission_snapshots", "plan_items", "login_sessions", "admin_log", "assist_requests", "documents", "consents"}


def test_every_statement_is_whole():
    stmts = db.schema_statements()
    tables = [s for s in stmts if s.upper().startswith("CREATE TABLE")]
    others = [s for s in stmts if not s.upper().startswith("CREATE TABLE")]
    # Only the CREATE DATABASE and USE lines may be anything else (ensure_schema skips them).
    assert all(s.upper().startswith(("CREATE DATABASE", "USE ")) for s in others), others
    names = {re.match(r"CREATE TABLE IF NOT EXISTS (\w+)", s).group(1) for s in tables}
    assert names == TABLES
    for s in tables:
        assert s.count("(") == s.count(")"), s[:60]
        assert s.endswith("COLLATE=utf8mb4_unicode_ci"), s[:60]
        assert "--" not in s


def test_semicolon_in_comment_does_not_split(tmp_path, monkeypatch):
    (tmp_path / "schema.sql").write_text(
        "-- header; with a semicolon\n"
        "CREATE TABLE IF NOT EXISTS t (\n"
        "  a INT,  -- note; more\n"
        "  b INT\n"
        ") ENGINE=InnoDB;\n", encoding="utf-8")
    monkeypatch.setattr(db, "ROOT", tmp_path)
    assert db.schema_statements() == ["CREATE TABLE IF NOT EXISTS t (\n  a INT,\n  b INT\n) ENGINE=InnoDB"]
