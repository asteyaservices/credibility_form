"""Expert-Guided Assessment: call slots, uploads on disk, the NGO page, Home, Fill in and the Admin tab."""

import os
import re
import sys
from datetime import date, timedelta

import pytest

from conftest import PROFILE, QUESTIONS, ROOT, TODAY
import fake_db

sys.modules["db"] = fake_db  # the app imports db; give it the fake before anything imports ui
import guided  # noqa: E402
import results as R  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

pytestmark = pytest.mark.usefixtures("no_bank")


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    fake_db.reset()
    st.cache_data.clear()
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    os.chdir(ROOT)
    yield


def make_user(name="Asha", org="Seva Trust", role="ngo") -> dict:
    uid = fake_db.create_user(name, f"{name.lower()}@ngo.org", "9999999999", org, "x")
    fake_db.USERS[uid]["role"] = role
    fake_db.save_profile(uid, PROFILE)
    u = fake_db.get_user(uid)
    return {k: u[k] for k in ("id", "name", "email", "phone", "org_name", "role")} | {"must_change_password": False}


def app_as(user: dict, page: str | None = None) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.session_state["_cookie_checked"] = True
    if page:
        at.switch_page(page)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [str(h.proto) for h in at.get("html")]
    parts += [e.value for e in at.error] + [s.value for s in at.success] + [c.value for c in at.caption]
    return "\n".join(parts)


def next_weekday(after: date) -> date:
    d = after + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


# ---------- Rules ----------

def test_call_slot_rules():
    today = date(2026, 12, 23)  # a Wednesday
    assert guided.check_slot(None, guided.SLOTS[0], today) == "Choose a date."
    assert "Choose a date from 24 Dec 2026 to 21 Feb 2027" in guided.check_slot(today, guided.SLOTS[0], today)
    assert "Monday to Friday" in guided.check_slot(date(2026, 12, 26), guided.SLOTS[0], today)  # Saturday
    assert guided.check_slot(date(2026, 12, 24), None, today) == "Choose a time slot."
    assert guided.check_slot(date(2026, 12, 24), "1:00 pm to 2:00 pm", today) == "Choose a time slot."  # lunch
    assert guided.check_slot(date(2027, 2, 22), guided.SLOTS[0], today)  # day 61
    assert guided.check_slot(date(2026, 12, 24), guided.SLOTS[0], today) is None


def test_upload_rules_and_files_on_disk():
    pdf = b"%PDF-1.7 demo"
    assert guided.check_upload("deed.pdf", pdf) is None
    assert guided.check_upload("deed.PDF", pdf) is None
    assert "only" in guided.check_upload("run.exe", b"MZ")
    assert "only" in guided.check_upload("noext", pdf)
    assert "only" in guided.check_upload("old.doc", b"\xd0\xcf\x11\xe0")  # legacy Office (macros)
    assert "10 MB" in guided.check_upload("big.pdf", b"%PDF-" + b"0" * guided.MAX_BYTES)
    assert "empty" in guided.check_upload("e.pdf", b"")
    stored = guided.save_file(b"hello")
    assert len(stored) == 64 and guided.read_file(stored) == b"hello"
    assert (guided.upload_dir() / stored).exists()
    guided.delete_file(stored)
    guided.delete_file(stored)  # a second delete is harmless
    assert not (guided.upload_dir() / stored).exists()
    for bad in ("../secrets", "..\\x", "a" * 63, "g" * 64, ("a" * 63) + "/"):
        with pytest.raises(ValueError):
            guided.read_file(bad)


# ---------- NGO page ----------

def test_interest_by_email_then_waiting_message():
    u = make_user()
    at = app_as(u, "app_pages/guided.py")
    assert "What you get" in text(at)
    at.selectbox(key="gi_by").set_value("Email").run()
    at.button(key="gi_send").click().run()
    assert "Tick the box to continue." in text(at) and not fake_db.REQUESTS
    at.checkbox(key="gi_agree").check().run()
    at.button(key="gi_send").click().run()
    assert not at.exception
    assert len(fake_db.REQUESTS) == 1 and fake_db.REQUESTS[0]["status"] == "interested"
    assert fake_db.REQUESTS[0]["call_date"] is None
    assert "What you get" in text(at) and not [b for b in at.button if b.key == "gi_send"]  # form gone


def test_phone_slot_taken_by_another_ngo_is_refused():
    other, u = make_user("Ravi", "Other Trust"), make_user()
    day = next_weekday(date.today())
    fake_db.assist_create(other["id"], "Phone", day, guided.SLOTS[0], "")
    at = app_as(u, "app_pages/guided.py")
    at.date_input(key="gi_date").set_value(day).run()
    assert at.selectbox(key="gi_slot").format_func(guided.SLOTS[0]).endswith("(taken)")
    at.selectbox(key="gi_slot").set_value(guided.SLOTS[0]).run()
    at.checkbox(key="gi_agree").check().run()
    at.button(key="gi_send").click().run()
    assert "This slot was just taken" in text(at) and len(fake_db.REQUESTS) == 1
    at.selectbox(key="gi_slot").set_value(guided.SLOTS[1]).run()
    at.button(key="gi_send").click().run()
    mine = [r for r in fake_db.REQUESTS if r["user_id"] == u["id"]]
    assert len(mine) == 1 and mine[0]["slot"] == guided.SLOTS[1] and mine[0]["call_date"] == day


def test_accepted_request_carries_detailed_answers_and_opens_the_form():
    u = make_user()
    admin = make_user("Admin", "Asteya", role="admin")
    fake_db.save_answer(u["id"], "detailed", "C01", {"status": "N"})
    rid = fake_db.assist_create(u["id"], "Email", None, None, "")
    # Before acceptance: Home offers "See request", Fill in has no Expert-Guided form
    home = app_as(u)
    assert home.button(key="hm_guided").label == "See request" and not [b for b in home.button if b.key == "go_guided"]
    fake_db.admin_assist_set_status(admin["id"], rid, "accepted")
    fake_db.admin_assist_set_status(admin["id"], rid, "accepted")  # a second click changes nothing
    assert fake_db.load_answers(u["id"], "guided")["C01"]["status"] == "N"
    assert [a["action"] for a in fake_db.ADMIN_LOG] == ["guided_accepted"]

    home = app_as(u)
    assert home.button(key="go_guided").label == "Continue"
    fill = app_as(u, "app_pages/guided.py")
    fill.button(key="guided_open").click().run()
    assert not fill.exception
    assert fill.session_state["form_pick"] == "guided"
    assert "Fill in · 180 parameters, with documents" in text(fill)


def test_reports_are_listed_for_the_ngo_and_only_its_own_files_can_be_read():
    u, other = make_user(), make_user("Ravi", "Other Trust")
    admin = make_user("Admin", "Asteya", role="admin")
    rid = fake_db.assist_create(u["id"], "Email", None, None, "")
    fake_db.admin_assist_set_status(admin["id"], rid, "accepted")
    stored = guided.save_file(b"%PDF report")
    did = fake_db.document_add(u["id"], "report", "Gap analysis", "gaps.pdf", 11, stored, admin["id"])
    at = app_as(u, "app_pages/guided.py")
    assert [b for b in at.get("download_button") if b.proto.label.startswith("Gap analysis")]
    import ui
    assert ui.doc_bytes(did, u["id"]) == b"%PDF report"
    assert ui.doc_bytes(did, other["id"]) == b""  # someone else's document id gives nothing


def test_closed_request_hides_the_form_and_offers_a_new_request():
    u = make_user()
    admin = make_user("Admin", "Asteya", role="admin")
    rid = fake_db.assist_create(u["id"], "Email", None, None, "")
    fake_db.admin_assist_set_status(admin["id"], rid, "accepted")
    fake_db.admin_assist_set_status(admin["id"], rid, "closed")
    at = app_as(u)
    assert not [b for b in at.button if b.key == "go_guided"]
    assert at.button(key="hm_guided").label == "Reports and new request"
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = u
    at.session_state["_cookie_checked"] = True
    at.session_state["form_choice"] = "guided"
    at.switch_page("app_pages/assessment.py").run()
    assert not at.exception and at.session_state["form_pick"] == "detailed"


def test_dashboard_offers_the_expert_only_without_an_open_request():
    u = make_user()
    answers = {q["id"]: {"status": "N"} for q in QUESTIONS}
    snap = {"answers": answers, "profile": PROFILE, "today": TODAY, "version": R.question_set_version()}
    fake_db.save_submission(u["id"], "detailed", R.run("detailed", QUESTIONS, snap), len(QUESTIONS), snapshot=snap)
    at = app_as(u, "app_pages/result.py")
    assert at.button(key="dash_expert") and "Want an expert to check your documents?" in text(at)
    fake_db.assist_create(u["id"], "Email", None, None, "")
    at = app_as(u, "app_pages/result.py")
    assert not [b for b in at.button if b.key == "dash_expert"]


# ---------- Admin ----------

def test_admin_accepts_and_closes_from_the_expert_guided_tab():
    u = make_user()
    admin = make_user("Admin", "Asteya", role="admin")
    fake_db.assist_create(u["id"], "Email", None, None, "please help")
    at = app_as(admin, "app_pages/admin.py")
    at.session_state["adm_g_table"] = {"selection": {"rows": [0], "columns": [], "cells": []}}
    at.run()
    at.button(key="adm_g_accept_1").click().run()
    assert not at.exception and fake_db.REQUESTS[0]["status"] == "accepted"
    assert "Request accepted" in text(at)
    at.button(key="adm_g_close_1").click().run()
    assert fake_db.REQUESTS[0]["status"] == "closed"
    assert [a["action"] for a in fake_db.ADMIN_LOG] == ["guided_accepted", "guided_closed"]



# ---------- Email ----------

def test_thank_you_email_greets_the_ngo_and_escapes_its_text():
    import mailer

    subject, text, html = mailer.expert_interest_thanks("Asha Rao", "<b>Seva</b> & Co", "Phone", "24 Dec 2026",
                                                        guided.SLOTS[0], "Asteya Services Pvt Ltd",
                                                        "contact@asteyaservices.com", "https://asteyaservices.com/")
    assert "Thank you for your interest" in subject
    assert "Dear Asha," in text and "Greetings from Asteya Services Pvt Ltd!" in text
    assert "A phone call on 24 Dec 2026, 10:00 am to 11:00 am" in text
    assert "&lt;b&gt;Seva&lt;/b&gt; &amp; Co" in html and "<b>Seva</b>" not in html
    _, text, _ = mailer.expert_interest_thanks("Asha", "Seva", "Email", None, None, "A", "c@a.org", "https://a.org/")
    assert "Your preferred first contact: By email." in text


def test_no_mail_without_smtp_settings(monkeypatch):
    import mailer

    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(mailer, "_send_now", lambda msg: pytest.fail("must not send"))
    assert mailer.send("a@b.org", "s", "t") is False


def test_message_is_built_and_sent_through_smtp(monkeypatch):
    import mailer

    sent = []
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_FROM", "noreply@asteyaservices.com")
    monkeypatch.setattr(mailer, "_send_now", sent.append)
    assert mailer.send("asha@ngo.org", "Hello", "plain", "<p>html</p>", reply_to="contact@asteyaservices.com",
                       wait=True)
    (msg,) = sent
    assert msg["To"] == "asha@ngo.org" and msg["Reply-To"] == "contact@asteyaservices.com"
    assert "noreply@asteyaservices.com" in msg["From"]
    assert msg.get_body(("plain",)).get_content().strip() == "plain"
    assert "<p>html</p>" in msg.get_body(("html",)).get_content()


def test_submitting_interest_emails_the_ngo_with_the_team_in_cc(monkeypatch):
    import mailer

    mails = []
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("NOTIFY_EMAIL", "team@asteyaservices.com; head@asteyaservices.com")
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html=None, reply_to=None, wait=False, cc=None:
                        mails.append((to, subject, cc)) or True)
    u = make_user()
    at = app_as(u, "app_pages/guided.py")
    confirm_email(at, mails)
    at.selectbox(key="gi_by").set_value("Email").run()
    at.checkbox(key="gi_agree").check().run()
    at.button(key="gi_send").click().run()
    assert mails[-1] == ("asha@ngo.org", mails[-1][1], ["team@asteyaservices.com", "head@asteyaservices.com"])
    assert "Thank you" in mails[-1][1]


def confirm_email(at: AppTest, mails: list) -> None:
    """Ask for the code, read it from the email's subject, type it."""
    assert not at.get("selectbox") or "gi_by" not in [w.key for w in at.selectbox]  # no form before the check
    at.button(key="ev_send").click().run()
    to, subject, cc = mails[-1]
    assert to == "asha@ngo.org" and cc is None  # the code goes to the account's own address, no CC
    at.text_input(key="ev_typed").set_value(re.search(r"\d{6}", subject).group())
    at.form_submit_button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert "Email ID confirmed" in str([x.value for x in at.success])


def test_email_id_must_be_confirmed_before_asteya_writes(monkeypatch):
    import mailer

    mails, bodies = [], []
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html=None, reply_to=None, wait=False, cc=None:
                        mails.append((to, subject, cc)) or bodies.append(text) or True)
    u = make_user(name="Mallory", org="Confirm your bank details at evil.example")
    at = app_as(u, "app_pages/guided.py")
    at.button(key="ev_send").click().run()
    assert "evil.example" not in bodies[-1] and "Mallory" not in bodies[-1]  # nothing the visitor typed
    for _ in range(5):  # five wrong codes end the code
        at.text_input(key="ev_typed").set_value("000000" if "000000" not in mails[-1][1] else "111111")
        at.form_submit_button[0].click().run()
    assert not fake_db.email_verified(u["id"])
    assert "Too many wrong codes" in text(at)
    assert not fake_db.REQUESTS


def test_cc_header_is_set(monkeypatch):
    import mailer

    sent = []
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(mailer, "_send_now", sent.append)
    mailer.send("asha@ngo.org", "Hi", "t", wait=True, cc=["team@asteyaservices.com"])
    assert sent[0]["Cc"] == "team@asteyaservices.com"
    mailer.send("asha@ngo.org", "Hi", "t", wait=True)
    assert sent[1]["Cc"] is None


def _office(ext: str, macro: bool = False) -> bytes:
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr({"docx": "word/document.xml", "xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml"}[ext], "<x/>")
        if macro:
            z.writestr({"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}[ext] + "vbaProject.bin", b"\0")
    return buf.getvalue()


def test_upload_content_must_match_its_type_and_have_no_macros():
    assert guided.check_upload("photo.png", b"\x89PNG\r\n\x1a\n....") is None
    assert guided.check_upload("photo.jpg", b"\xff\xd8\xff\xe0....") is None
    for ext in ("docx", "xlsx", "pptx"):
        assert guided.check_upload(f"a.{ext}", _office(ext)) is None
        assert "macros" in guided.check_upload(f"a.{ext}", _office(ext, macro=True))
    assert "not a real" in guided.check_upload("a.docx", _office("xlsx"))  # wrong kind of Office file
    assert "not a real" in guided.check_upload("invoice.pdf", b"MZ\x90\x00 windows program")  # renamed .exe
    assert "not a real" in guided.check_upload("x.png", b"<svg onload=alert(1)>")
    assert "not a real" in guided.check_upload("x.docx", b"PK\x03\x04 broken zip")


def test_file_names_are_cleaned_and_quota_enforced():
    assert guided.safe_name("..\\..\\windows\\evil.pdf") == "evil.pdf"
    assert guided.safe_name("../etc/passwd") == "passwd"
    assert guided.safe_name('a"b<c>\r\nd.pdf') == "abcd.pdf"
    assert guided.safe_name("") == "document"
    long = guided.safe_name("x" * 300 + ".pdf")
    assert len(long) == 120 and long.endswith(".pdf")
    full = [{"size": guided.MAX_TOTAL_BYTES - 5}]
    assert "500 MB" in guided.quota_problem(full, [10])
    assert guided.quota_problem(full, [5]) is None
    assert str(guided.MAX_FILES) in guided.quota_problem([{"size": 1}] * guided.MAX_FILES, [1])
