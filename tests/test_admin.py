"""Admin account management and password reset, with AppTest and the in-memory fake database."""

import os
import sys

import pytest

from conftest import ROOT, first_look
import fake_db

sys.modules["db"] = fake_db  # the app imports db; give it the fake before anything imports ui
import auth  # noqa: E402
import results as R  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from conftest import FIRST_LOOK, PROFILE, TODAY  # noqa: E402

pytestmark = pytest.mark.usefixtures("no_bank")


@pytest.fixture(autouse=True)
def clean():
    fake_db.reset()
    st.cache_data.clear()
    os.chdir(ROOT)
    yield


def make_user(name, org, password="original-pass", role="ngo"):
    uid = fake_db.create_user(name, f"{name.lower()}@ngo.org", "9999999999", org, auth.hash_password(password))
    fake_db.USERS[uid]["role"] = role
    fake_db.save_profile(uid, PROFILE)
    return fake_db.get_user(uid)


def session(user) -> dict:
    return {k: user[k] for k in ("id", "name", "email", "phone", "org_name", "role")} | {
        "must_change_password": bool(user["must_change_password"])}


def app_as(user=None) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = session(user) if user else None
    at.session_state["_cookie_checked"] = True
    return at


def open_admin(admin) -> AppTest:
    at = app_as(admin)
    at.switch_page("app_pages/admin.py").run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def pick_user(at: AppTest, email: str) -> AppTest:
    """Select a user's row in the Users table (AppTest sets the selection through session state)."""
    at.text_input(key="adm_user_q").set_value(email).run()
    at.session_state["adm_users_table"] = {"selection": {"rows": [0], "columns": [], "cells": []}}
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def sign_in(email, password) -> AppTest:
    at = app_as(None)
    at.switch_page("app_pages/signin.py").run()
    at.text_input(key="si_email").set_value(email)
    at.text_input(key="si_password").set_value(password)
    at.form_submit_button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def html(at) -> str:
    return " ".join(str(h.proto.body) for h in at.get("html"))


def test_non_admin_cannot_open_the_admin_page():
    ngo = make_user("Asha", "Seva Trust")
    at = app_as(ngo)
    at.switch_page("app_pages/admin.py").run()
    # Not even registered for an NGO: Streamlit opens Home instead
    assert "All NGOs at a glance" not in html(at) and not at.tabs


def test_reset_password_gives_a_temporary_password_and_forces_a_new_one():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust")
    fake_db.create_session(ngo["id"])  # signed in somewhere
    at = pick_user(open_admin(admin), "asha@ngo.org")
    at.button(key=f"adm_reset_{ngo['id']}").click().run()
    temp = next(c.value for c in at.code)
    assert len(temp) == 12 and auth.verify_password(temp, fake_db.USERS[ngo["id"]]["password_hash"])
    assert fake_db.USERS[ngo["id"]]["must_change_password"] == 1
    assert ngo["id"] not in fake_db.SESSIONS.values()  # signed out everywhere
    assert fake_db.ADMIN_LOG[-1]["action"] == "reset_password"

    # The old password no longer works; the temporary one leads to "Choose a new password" only
    assert any("not correct" in str(h.proto.body) for h in sign_in("asha@ngo.org", "original-pass").get("html"))
    at = sign_in("asha@ngo.org", temp)
    at.run()
    assert at.session_state["user"]["must_change_password"] is True
    assert "Choose a new password" in html(at)
    at.text_input[0].set_value("short")
    at.text_input[1].set_value("short")
    at.form_submit_button[0].click().run()
    assert any("at least 8" in e.value for e in at.error)
    at.text_input[0].set_value("my-own-password")
    at.text_input[1].set_value("my-own-password")
    at.form_submit_button[0].click().run()
    assert not at.exception
    assert fake_db.USERS[ngo["id"]]["must_change_password"] == 0
    assert auth.verify_password("my-own-password", fake_db.USERS[ngo["id"]]["password_hash"])
    assert at.session_state["user"]["must_change_password"] is False
    assert "Choose a new password" not in html(at)  # the normal app again


def test_turned_off_account_cannot_sign_in_and_open_sessions_end():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust")
    token = fake_db.create_session(ngo["id"])
    at = pick_user(open_admin(admin), "asha@ngo.org")
    at.button(key=f"adm_active_{ngo['id']}").click().run()
    assert fake_db.USERS[ngo["id"]]["active"] == 0 and fake_db.session_user(token) is None

    at = sign_in("asha@ngo.org", "original-pass")
    assert at.session_state["user"] is None
    assert "This account is turned off" in html(at)

    # A browser that was already open is signed out on its next page load
    open_tab = app_as(ngo)
    open_tab.run()
    assert open_tab.session_state["user"] is None
    assert any("turned off" in w.value for w in open_tab.warning)

    # Turned back on: signs in again
    at = pick_user(open_admin(admin), "asha@ngo.org")
    at.button(key=f"adm_active_{ngo['id']}").click().run()
    assert sign_in("asha@ngo.org", "original-pass").session_state["user"]["id"] == ngo["id"]


def test_make_admin_and_the_last_admin_is_protected():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust")
    at = open_admin(admin)
    # Own account: role and turn-off are disabled
    at = pick_user(at, "admin@ngo.org")
    assert at.button(key=f"adm_signout_{admin['id']}").disabled
    with pytest.raises(fake_db.LastAdmin):
        fake_db.admin_set_role(admin["id"], admin["id"], "ngo")
    with pytest.raises(fake_db.LastAdmin):
        fake_db.admin_set_active(admin["id"], admin["id"], False)

    at = pick_user(open_admin(admin), "asha@ngo.org")
    at.button(key=f"adm_role_{ngo['id']}").click().run()
    assert fake_db.USERS[ngo["id"]]["role"] == "admin"
    # With two admins, one can now be removed
    fake_db.admin_set_role(ngo["id"], admin["id"], "ngo")
    st.cache_data.clear()  # what the Admin page's forget_account_status() does after every change
    assert fake_db.USERS[admin["id"]]["role"] == "ngo"
    # ...and the removed admin loses the Admin page on the next load
    at = app_as({**fake_db.get_user(admin["id"]), "role": "admin"})
    at.switch_page("app_pages/admin.py").run()
    assert at.session_state["user"]["role"] == "ngo"
    assert "All NGOs at a glance" not in html(at)


def test_activity_lists_every_admin_change():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust")
    fake_db.admin_sign_out_everywhere(admin["id"], ngo["id"])
    fake_db.admin_reset_password(admin["id"], ngo["id"], auth.hash_password("x" * 12))
    at = open_admin(admin)
    log = at.dataframe[-1].value
    assert list(log["action"]) == ["Password reset", "Signed out everywhere"]
    assert set(log["org_name"]) == {"Seva Trust"}


def submit(user, answers):
    for qid, a in answers.items():
        fake_db.save_answer(user["id"], "first", qid, a)
    snap = {"answers": answers, "profile": PROFILE, "today": TODAY}
    return fake_db.save_submission(user["id"], "first", R.run("first", FIRST_LOOK, snap), 10, snapshot=snap)


def test_admin_opens_an_ngos_dashboard_read_only():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust")
    submit(ngo, first_look({"S01", "S02", "S03"}))
    at = pick_user(open_admin(admin), "asha@ngo.org")
    at.button(key=f"adm_dash_{ngo['id']}").click().run()
    assert not at.exception
    assert any("Seva Trust" in i.value and "as an admin" in i.value for i in at.info)
    assert "Seva Trust, submitted" in html(at)
    assert not [b for b in at.button if b.key and (b.key.startswith("upd_") or b.key.startswith("update_answers"))]
    assert [b.key for b in at.get("download_button")] == ["dl_pdf_first"]  # the PDF is still there
    at.button(key="back_to_admin").click().run()
    assert "admin_view" not in at.session_state


def test_an_ngo_cannot_use_the_admin_view():
    owner, other = make_user("Asha", "Seva Trust"), make_user("Ravi", "Other NGO")
    submit(owner, first_look({"S01"}))
    at = app_as(other)
    at.session_state["admin_view"] = owner["id"]  # ignored: not an admin
    at.switch_page("app_pages/result.py").run()
    assert "Seva Trust" not in html(at)
    assert not any("as an admin" in i.value for i in at.info)


def test_a_stale_row_selection_never_opens_another_account():
    admin = make_user("Admin", "Asteya", role="admin")
    make_user("Asha", "Seva Trust"), make_user("Ravi", "Jan Seva")
    at = pick_user(open_admin(admin), "asha@ngo.org")
    assert at.get("subheader") and "Seva Trust" in [s.value for s in at.get("subheader")]
    # The rows change (a new search): the old position would now point at someone else, so it is dropped
    at.text_input(key="adm_user_q").set_value("ngo.org").run()
    assert not at.exception
    assert "Seva Trust" not in [s.value for s in at.get("subheader")]
    # A position past the end of the table (rows removed meanwhile) shows nothing instead of crashing
    at.session_state["adm_users_table"] = {"selection": {"rows": [99], "columns": [], "cells": []}}
    at.run()
    assert not at.exception


def test_a_removed_admin_cannot_act_from_a_page_already_open():
    admin, other = make_user("Admin", "Asteya", role="admin"), make_user("Boss", "Asteya", role="admin")
    ngo = make_user("Asha", "Seva Trust")
    at = pick_user(open_admin(admin), "asha@ngo.org")
    fake_db.admin_set_role(other["id"], admin["id"], "ngo")  # demoted by another admin meanwhile
    before = fake_db.USERS[ngo["id"]]["password_hash"]
    at.button(key=f"adm_reset_{ngo['id']}").click().run()
    assert fake_db.USERS[ngo["id"]]["password_hash"] == before  # nothing changed
    assert "All NGOs at a glance" not in html(at)


def test_sign_out_everywhere_ends_a_tab_that_is_already_open():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust", "Seva-Trust-2026")
    at = sign_in("asha@ngo.org", "Seva-Trust-2026")
    assert at.session_state["user"]["email"] == "asha@ngo.org"
    fake_db.admin_sign_out_everywhere(admin["id"], ngo["id"])
    st.cache_data.clear()  # what forget_account_status() does; otherwise within a minute
    at.run()
    assert at.session_state["user"] is None
    assert "You were signed out of this browser" in str([w.value for w in at.warning])


def test_admin_own_test_submissions_are_left_out_of_ngo_figures():
    admin, ngo = make_user("Admin", "Asteya", role="admin"), make_user("Asha", "Seva Trust")
    submit(admin, first_look("A"))  # staff trying the form
    at = open_admin(admin)
    assert '<b>0</b><span>NGOs that submitted' in html(at)
    submit(ngo, first_look("A"))
    at = open_admin(admin)
    assert '<b>1</b><span>NGOs that submitted' in html(at)
