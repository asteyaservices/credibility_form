"""DPDP: the privacy notice, consent records (register, Expert-Guided), and erasure on request."""

import os
import sys

import pytest

from conftest import PROFILE, ROOT
import fake_db

sys.modules["db"] = fake_db  # the app imports db; give it the fake before anything imports ui
import guided  # noqa: E402
import privacy  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

pytestmark = pytest.mark.usefixtures("no_bank")
OWNER, CONTACT = "Asteya Services Pvt Ltd", "contact@asteyaservices.com"


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    fake_db.reset()
    st.cache_data.clear()
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.delenv("ASSESSMENT_OWNER", raising=False)
    monkeypatch.delenv("CONTACT_EMAIL", raising=False)
    os.chdir(ROOT)
    yield


def session(uid: int) -> dict:
    u = fake_db.USERS[uid]
    return {k: u[k] for k in ("id", "name", "email", "phone", "org_name", "role")} | {"must_change_password": False}


def app(user=None, page=None) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.session_state["_cookie_checked"] = True
    if page:
        at.switch_page(page)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def all_text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [e.value for e in at.error]
    return " ".join(" ".join(parts + [s.value for s in at.success]).split())  # line breaks do not matter


# ---------- The notice ----------

def test_notice_itemises_data_purposes_rights_and_the_board():
    text = " ".join(privacy.notice(OWNER, CONTACT).split())
    for must in ("name, email ID and phone number", "password", "Organisation details", "key details you enter",
                 "documents you upload", "withdraw your consent", "nominate a person", "grievance",
                 "Data Protection Board of India", "Eighth Schedule", privacy.NOTICE_VERSION, CONTACT, OWNER):
        assert must in text, must
    assert privacy.sha256(privacy.notice(OWNER, CONTACT)) == privacy.record("account", OWNER, CONTACT, "x", "register")["notice_sha256"]
    assert privacy.email_sha256(" Asha@NGO.org ") == privacy.email_sha256("asha@ngo.org")


def test_privacy_page_opens_signed_out_and_signed_in():
    at = app(page="app_pages/privacy.py")
    assert "Data Protection Board of India" in all_text(at)
    uid = fake_db.create_user("Asha", "asha@ngo.org", "9999999999", "Seva Trust", "x")
    at = app(session(uid), "app_pages/privacy.py")
    assert "Data Protection Board of India" in all_text(at)


# ---------- Consent records ----------

def register(tick: bool) -> AppTest:
    at = app()
    at.text_input(key="reg_name").set_value("Asha Rao")
    at.text_input(key="reg_email").set_value("Asha@NGO.org")
    at.text_input(key="reg_phone").set_value("9876543210")
    at.text_input(key="reg_org").set_value("Seva Trust")
    at.text_input(key="reg_password").set_value("long-enough-1")
    if tick:
        at.checkbox(key="reg_consent").check()
    at.button(key="FormSubmitter:register-Create account").click().run()
    return at


def test_no_account_without_consent():
    register(tick=False)
    assert not fake_db.USERS and not fake_db.CONSENTS


def test_registering_records_the_exact_consent_and_notice():
    register(tick=True)
    assert len(fake_db.USERS) == 1
    (c,) = fake_db.CONSENTS
    assert c["user_id"] == 1 and c["purpose"] == "account" and c["action"] == "given" and c["source"] == "register"
    assert c["consent_text"] == privacy.account_consent(OWNER)
    assert c["notice_version"] == privacy.NOTICE_VERSION
    assert c["notice_sha256"] == privacy.sha256(privacy.notice(OWNER, CONTACT))
    assert c["email_sha256"] == privacy.email_sha256("asha@ngo.org")


def test_expert_guided_interest_records_its_own_consent_and_account_shows_both():
    uid = fake_db.create_user("Asha", "asha@ngo.org", "9999999999", "Seva Trust", "x",
                              consent=privacy.record("account", OWNER, CONTACT, "agreed", "register"))
    fake_db.save_profile(uid, PROFILE)
    at = app(session(uid), "app_pages/guided.py")
    at.selectbox(key="gi_by").set_value("Email").run()
    at.checkbox(key="gi_agree").check().run()
    at.button(key="gi_send").click().run()
    assert [c["purpose"] for c in fake_db.CONSENTS] == ["account", "expert_guided"]
    assert fake_db.CONSENTS[1]["consent_text"] == privacy.expert_consent(OWNER)
    at = app(session(uid), "app_pages/account.py")
    text = all_text(at)
    assert "Your account and assessments" in text and "Expert-Guided Assessment" in text
    assert "withdraw your consent" in text


# ---------- Erasure on request (admin) ----------

def test_admin_erases_an_account_and_keeps_only_proof_of_withdrawal():
    admin = fake_db.create_user("Admin", "admin@asteya.org", "9000000000", "Asteya", "x")
    fake_db.USERS[admin]["role"] = "admin"
    uid = fake_db.create_user("Asha", "asha@ngo.org", "9999999999", "Seva Trust", "x",
                              consent=privacy.record("account", OWNER, CONTACT, "agreed", "register"))
    fake_db.save_profile(uid, PROFILE)
    fake_db.save_answer(uid, "detailed", "C01", {"status": "A"})
    fake_db.assist_create(uid, "Email", None, None, "", consent=privacy.record("expert_guided", OWNER, CONTACT,
                                                                                "agreed", "expert_interest"))
    fake_db.admin_set_active(admin, uid, True)  # an admin_log line about this user
    stored = guided.save_file(b"%PDF deed")
    fake_db.document_add(uid, "upload", "C01", "deed.pdf", 9, stored, uid)

    at = app(session(admin), "app_pages/admin.py")
    at.text_input(key="adm_user_q").set_value("asha@ngo.org").run()
    at.session_state["adm_users_table"] = {"selection": {"rows": [0], "columns": [], "cells": []}}
    at.run()
    at.text_input(key=f"adm_erase_confirm_{uid}").set_value("wrong@ngo.org").run()
    at.button(key=f"adm_erase_{uid}").click().run()
    assert uid in fake_db.USERS and "Type the account's email ID exactly" in all_text(at)

    at.text_input(key=f"adm_erase_confirm_{uid}").set_value("Asha@ngo.org").run()
    at.button(key=f"adm_erase_{uid}").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert uid not in fake_db.USERS and uid not in fake_db.PROFILES
    assert not fake_db.load_answers(uid, "detailed") and not fake_db.REQUESTS and not fake_db.DOCS
    assert not (guided.upload_dir() / stored).exists()
    # Proof stays, unlinked from the account and without the email ID itself
    assert all(c["user_id"] is None for c in fake_db.CONSENTS)
    assert sorted((c["purpose"], c["action"]) for c in fake_db.CONSENTS) == [
        ("account", "given"), ("account", "withdrawn"), ("expert_guided", "given"), ("expert_guided", "withdrawn")]
    assert {c["email_sha256"] for c in fake_db.CONSENTS} == {privacy.email_sha256("asha@ngo.org")}
    assert all(x["user_id"] is None for x in fake_db.ADMIN_LOG)
    assert fake_db.ADMIN_LOG[-1]["action"] == "erase_account" and "asha" not in fake_db.ADMIN_LOG[-1]["detail"]
    assert "Account erased" in all_text(at)


def test_admins_and_people_with_admin_history_cannot_be_erased():
    a1 = fake_db.create_user("A1", "a1@asteya.org", "9", "Asteya", "x")
    a2 = fake_db.create_user("A2", "a2@asteya.org", "9", "Asteya", "x")
    for a in (a1, a2):
        fake_db.USERS[a]["role"] = "admin"
    with pytest.raises(fake_db.CannotErase):
        fake_db.admin_erase_user(a1, a2, privacy.NOTICE_VERSION)
    fake_db.admin_sign_out_everywhere(a2, a1)  # a2 made an admin change
    fake_db.USERS[a2]["role"] = "ngo"
    with pytest.raises(fake_db.CannotErase):
        fake_db.admin_erase_user(a1, a2, privacy.NOTICE_VERSION)
    assert a2 in fake_db.USERS


def test_an_erased_account_is_signed_out():
    uid = fake_db.create_user("Asha", "asha@ngo.org", "9999999999", "Seva Trust", "x")
    user = session(uid)
    del fake_db.USERS[uid]
    at = app(user)
    assert at.session_state["user"] is None
