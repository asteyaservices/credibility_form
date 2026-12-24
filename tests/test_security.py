"""Protections added in the OWASP WSTG review: attempt limits, password rules, CSV export safety, client
address, and errors that never show details to visitors. AppTest with the in-memory fake database."""

import io
import os
import sys

import pandas as pd
import pytest

from conftest import ROOT
import fake_db

sys.modules["db"] = fake_db  # the app imports db; give it the fake before anything imports ui
import auth  # noqa: E402
import ratelimit as RL  # noqa: E402
import streamlit as st  # noqa: E402
import ui  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402


@pytest.fixture(autouse=True)
def clean():
    fake_db.reset()
    st.cache_data.clear()
    st.cache_resource.clear()
    os.chdir(ROOT)
    yield


def make_user(email="asha@ngo.org", password="Seva-Trust-2026"):
    uid = fake_db.create_user("Asha", email, "9999999999", "Seva Trust", auth.hash_password(password))
    return fake_db.get_user(uid)


def app(page: str) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = None
    at.session_state["_cookie_checked"] = True
    at.switch_page(page).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def html(at) -> str:
    return " ".join(str(h.proto.body) for h in at.get("html"))


def try_sign_in(at: AppTest, email: str, password: str) -> AppTest:
    at.text_input(key="si_email").set_value(email)
    at.text_input(key="si_password").set_value(password)
    at.form_submit_button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


# --- Sign-in lockout (WSTG-ATHN-03) ---

def test_five_wrong_passwords_lock_the_account_even_for_the_right_one():
    make_user()
    at = app("app_pages/signin.py")
    for _ in range(5):
        try_sign_in(at, "asha@ngo.org", "wrong-password")
        assert "not correct" in html(at)
    try_sign_in(at, "asha@ngo.org", "Seva-Trust-2026")
    assert "Too many attempts. Please wait 15 minutes" in html(at)
    assert at.session_state["user"] is None


def test_a_successful_sign_in_clears_earlier_failures():
    make_user()
    at = app("app_pages/signin.py")
    for _ in range(4):
        try_sign_in(at, "asha@ngo.org", "wrong-password")
    try_sign_in(at, "asha@ngo.org", "Seva-Trust-2026")
    assert at.session_state["user"]["email"] == "asha@ngo.org"
    assert RL.blocked_for("signin_email", "asha@ngo.org", RL.SIGNIN_PER_EMAIL) == 0


def test_unknown_email_gets_the_same_message_and_is_limited_too():
    make_user()
    at = app("app_pages/signin.py")
    try_sign_in(at, "nobody@ngo.org", "whatever-pass")
    unknown = html(at)
    at2 = try_sign_in(app("app_pages/signin.py"), "asha@ngo.org", "whatever-pass")
    assert "The email ID or password is not correct." in unknown and "not correct" in html(at2)
    for _ in range(4):
        try_sign_in(at, "nobody@ngo.org", "whatever-pass")
    try_sign_in(at, "nobody@ngo.org", "whatever-pass")
    assert "Too many attempts" in html(at)


def test_one_address_is_limited_across_accounts(monkeypatch):
    monkeypatch.setattr(ui, "client_ip", lambda: "203.0.113.7")
    at = app("app_pages/signin.py")
    for i in range(20):  # 20 different email IDs, 1 wrong password each
        try_sign_in(at, f"user{i}@ngo.org", "wrong-password")
    try_sign_in(at, "another@ngo.org", "wrong-password")
    assert "Too many attempts" in html(at)


def test_limits_expire(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(RL.time, "monotonic", lambda: now[0])
    for _ in range(5):
        RL.hit("signin_email", "a@b.org")
    assert RL.blocked_for("signin_email", "a@b.org", RL.SIGNIN_PER_EMAIL) == 901
    now[0] += 901
    assert RL.blocked_for("signin_email", "a@b.org", RL.SIGNIN_PER_EMAIL) == 0
    assert RL.blocked_for("signin_email", None, RL.SIGNIN_PER_EMAIL) == 0  # no key: never limited
    assert RL.wait_text(30) == "1 minute" and RL.wait_text(901) == "16 minutes"


# --- Registration (WSTG-IDNT-02, ATHN-07) ---

def fill_register(at: AppTest, email: str, password="Good-pass-2026", phone="+91 98765 43210") -> AppTest:
    for key, value in (("reg_name", "Asha"), ("reg_email", email), ("reg_phone", phone),
                       ("reg_org", "Seva Trust"), ("reg_password", password)):
        at.text_input(key=key).set_value(value)
    at.checkbox(key="reg_consent").check()
    at.form_submit_button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_new_accounts_per_address_are_limited(monkeypatch):
    assert RL.REGISTER_PER_IP == (30, 3600)  # 30 an hour: offices, workshops and mobile networks share addresses
    monkeypatch.setattr(RL, "REGISTER_PER_IP", (5, 3600))  # same rule, smaller number, so the test is quick
    monkeypatch.setattr(ui, "client_ip", lambda: "203.0.113.9")
    for i in range(5):
        at = fill_register(app("app_pages/register.py"), f"ngo{i}@ngo.org")
        assert at.session_state["user"]["email"] == f"ngo{i}@ngo.org"
    at = fill_register(app("app_pages/register.py"), "ngo5@ngo.org")
    assert at.session_state["user"] is None
    assert "Too many new accounts from this network" in html(at)
    assert len(fake_db.USERS) == 5


@pytest.mark.parametrize("password,phone,message", [
    ("password123", "9876543210", "too easy to guess"),
    ("aaaaaaaabbbb", "9876543210", "too easy to guess"),
    ("my-pranav-secret", "9876543210", "email ID or organisation name"),
    ("Good-pass-2026", "98765", "at least 10 digits"),
    ("Good-pass-2026", "98765<script>43210", "at least 10 digits"),
])
def test_weak_passwords_and_bad_phones_are_refused(password, phone, message):
    at = fill_register(app("app_pages/register.py"), "pranav@ngo.org", password, phone)
    assert at.session_state["user"] is None and message in html(at)
    assert not fake_db.USERS


def test_password_rules():
    assert auth.password_problem("short") == "Use at least 8 characters."
    assert auth.password_problem("x" * 120 + "Yz1!-abcd") == "Use at most 128 characters."
    assert "too easy" in auth.password_problem("PASSWORD@123")
    assert "email ID" in auth.password_problem("ravi-kumar-2026", "ravi@ngo.org")
    assert "organisation" in auth.password_problem("Seva Trust", "x@ngo.org", "seva trust")
    assert auth.password_problem("ab@x-a-long-one", "ab@x.org") is None  # a 2-letter local part is not checked
    assert auth.password_problem("Seva-Trust-2026", "asha@ngo.org", "Seva Trust") is None


@pytest.mark.parametrize("email,ok", [
    ("asha@ngo.org", True),
    ("asha@ngo.org\r\nBcc: x@evil.example", False),  # header injection
    ("a sha@ngo.org", False),
    ("<asha@ngo.org>", False),
    ("asha@ngo.org,x@evil.example", False),
    ("a" * 190 + "@ngo.org", False),
])
def test_email_ids_are_plain_addresses(email, ok):
    assert auth.valid_email(email) is ok


def test_wrong_email_costs_a_full_hash():
    """verify_or_dummy runs scrypt even without an account, so response time does not reveal accounts."""
    calls = []
    real = auth.hashlib.scrypt
    auth.hashlib.scrypt = lambda *a, **k: calls.append(1) or real(*a, **k)
    try:
        assert auth.verify_or_dummy("anything-at-all", None) is False
    finally:
        auth.hashlib.scrypt = real
    assert calls == [1]


# --- CSV exports (WSTG-BUSL-09 / formula injection) ---

def test_csv_exports_neutralise_formulas():
    df = pd.DataFrame({"org": ["=HYPERLINK(\"http://evil\",\"x\")", "+1", "-2", "@SUM(A1)", "\tx", "Seva Trust"],
                       "score": [1.5, 2, 3, 4, 5, 6],
                       "note": [None, "ok", "=1+1", "a=b", "", "-"]})
    text = ui.csv_bytes(df).decode("utf-8-sig")
    rows = pd.read_csv(io.StringIO(text), keep_default_na=False)
    assert list(rows["org"]) == ["'=HYPERLINK(\"http://evil\",\"x\")", "'+1", "'-2", "'@SUM(A1)", "'\tx",
                                 "Seva Trust"]
    assert list(rows["score"]) == [1.5, 2, 3, 4, 5, 6]  # numbers stay numbers
    assert list(rows["note"]) == ["", "ok", "'=1+1", "a=b", "", "'-"]
    assert ui.csv_bytes(df).startswith(b"\xef\xbb\xbf")  # BOM for Excel


# --- Client address (rate-limit key) ---

def test_client_ip_uses_the_proxy_header_only_when_told(monkeypatch):
    class Ctx:
        headers = {"X-Real-IP": "198.51.100.4"}
        ip_address = "127.0.0.1"
    monkeypatch.setattr(ui.st, "context", Ctx())
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    assert ui.client_ip() is None  # direct loopback, header ignored (anyone could send it)
    monkeypatch.setenv("TRUST_PROXY", "1")
    assert ui.client_ip() == "198.51.100.4"
    Ctx.headers = {}
    assert ui.client_ip() is None
    Ctx.headers = {"X-Forwarded-For": "198.51.100.9, 10.0.0.2"}
    assert ui.client_ip() == "10.0.0.2"  # the entry our own proxy added (earlier ones can be forged)


def test_a_proxy_without_trust_proxy_never_makes_one_shared_limit(monkeypatch):
    """nginx on another machine or in Docker: Streamlit sees the proxy's address for every visitor. Counting
    it would let a few registrations block the whole site, so no address is used (per-email limits stay)."""
    class Ctx:
        headers = {"X-Forwarded-For": "198.51.100.4"}
        ip_address = "172.17.0.1"
    monkeypatch.setattr(ui.st, "context", Ctx())
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    assert ui.client_ip() is None
    Ctx.headers = {}
    assert ui.client_ip() == "172.17.0.1"  # a visitor reaching the app directly


# --- Error handling (WSTG-ERRH-01/02) ---

def test_setup_problems_show_no_details(monkeypatch):
    monkeypatch.setattr(fake_db, "config_problem", lambda: "MYSQL_PASSWORD is missing in /srv/app/.env")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    shown = " ".join(e.value for e in at.error)
    assert "not available right now" in shown
    assert "MYSQL" not in shown and ".env" not in shown and not at.exception


def test_connection_errors_show_no_details(monkeypatch):
    def broken():
        raise RuntimeError("(2003) Can't connect to MySQL server on '10.0.0.5' password=hunter2")
    monkeypatch.setattr(fake_db, "ensure_schema", broken)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    shown = " ".join(e.value for e in at.error)
    assert "not available right now" in shown
    assert "10.0.0.5" not in shown and "hunter2" not in shown and not at.exception


def test_streamlit_hides_error_details_and_sends_no_usage_data():
    import tomllib
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["client"]["showErrorDetails"] == "none"
    assert cfg["browser"]["gatherUsageStats"] is False
    s = cfg["server"]
    assert s["enableXsrfProtection"] and s["enableCORS"] and not s["enableAgentApi"]
    assert s["maxUploadSize"] == 10


def test_a_test_run_cannot_send_real_email():
    """test_schema.py loads the real db.py (and so .env): the SMTP settings must still be blank here."""
    import mailer
    assert not mailer.configured() and not os.environ.get("NOTIFY_EMAIL")


def test_look_alike_spellings_share_the_accounts_limit(monkeypatch):
    """MySQL matches 'ásha@' to 'asha@': the limit is on the account found, not on the spelling typed."""
    import unicodedata
    make_user()
    real = fake_db.get_user_by_email
    fold = lambda e: unicodedata.normalize("NFKD", e).encode("ascii", "ignore").decode()  # noqa: E731
    monkeypatch.setattr(fake_db, "get_user_by_email", lambda e: real(fold(e)))
    at = app("app_pages/signin.py")
    for spelling in ("asha@ngo.org", "ásha@ngo.org", "àsha@ngo.org", "âsha@ngo.org", "äsha@ngo.org"):
        try_sign_in(at, spelling, "wrong-password")
    try_sign_in(at, "ãsha@ngo.org", "Seva-Trust-2026")  # a sixth spelling, with the right password
    assert "Too many attempts" in html(at) and at.session_state["user"] is None


def test_attempts_are_checked_and_counted_in_one_step():
    rule = (3, 900)
    assert [RL.attempt(("t", "k", rule)) for _ in range(4)][:3] == [0, 0, 0]
    assert RL.attempt(("t", "k", rule)) > 0  # the 4th and later are refused, and not counted
    RL.release("t", "k")  # a right password gives its attempt back
    assert RL.attempt(("t", "k", rule)) == 0


def test_a_flood_of_new_keys_keeps_lockouts_in_force(monkeypatch):
    monkeypatch.setattr(RL, "MAX_KEYS", 100)
    for _ in range(5):
        RL.hit("signin_email", "victim")
    for i in range(300):
        RL.hit("signin_ip", f"10.0.0.{i}")
    assert RL.blocked_for("signin_email", "victim", RL.SIGNIN_PER_EMAIL) > 0  # still locked out
    assert len(RL._hits) <= 100


@pytest.mark.parametrize("email", ["josé@ngo.org", "ｒａｖｉ@ngo.org", "asha\x00@ngo.org", "as\x7fha@ngo.org"])
def test_new_email_ids_are_plain_ascii(email):
    assert not auth.valid_email(email)


def test_a_stranger_guessing_elsewhere_does_not_lock_the_owner_out(monkeypatch):
    make_user()
    where = {"ip": "198.51.100.1"}
    monkeypatch.setattr(ui, "client_ip", lambda: where["ip"])
    at = app("app_pages/signin.py")
    for _ in range(5):
        try_sign_in(at, "asha@ngo.org", "wrong-password")
    try_sign_in(at, "asha@ngo.org", "Seva-Trust-2026")
    assert "Too many attempts" in html(at)  # the guesser's own address is stopped
    where["ip"] = "203.0.113.50"  # the owner, from the office
    owner = try_sign_in(app("app_pages/signin.py"), "asha@ngo.org", "Seva-Trust-2026")
    assert owner.session_state["user"]["email"] == "asha@ngo.org"


def test_ipv6_addresses_are_limited_by_their_64_network():
    assert ui.limit_key("2001:db8:1:2:aaaa::1") == ui.limit_key("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert ui.limit_key("::ffff:203.0.113.5") == "203.0.113.5" and ui.limit_key("203.0.113.5") == "203.0.113.5"
    assert ui.limit_key("::1") is None
