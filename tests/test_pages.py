"""Score dashboard pages with Streamlit's AppTest, against the in-memory fake database (no MySQL needed)."""

import os
import sys
from datetime import datetime

import pytest

from conftest import FIRST_LOOK, PROFILE, QUESTIONS, QUICK, ROOT, TODAY, first_look
import fake_db

sys.modules["db"] = fake_db  # the app imports db; give it the fake before anything imports ui
import results as R  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

pytestmark = pytest.mark.usefixtures("no_bank")


@pytest.fixture(autouse=True)
def clean():
    fake_db.reset()
    st.cache_data.clear()
    os.chdir(ROOT)
    yield


def make_user(name="Asha", org="Seva Trust") -> dict:
    uid = fake_db.create_user(name, f"{name.lower()}@ngo.org", "9999999999", org, "x")
    fake_db.save_profile(uid, PROFILE)
    return fake_db.get_user(uid)


def submit(user: dict, form: str, answers: dict, when: datetime | None = None) -> int:
    """Save answers and a submission with its snapshot, as the assessment page does."""
    for qid, a in answers.items():
        fake_db.save_answer(user["id"], form, qid, a)
    qs = {"first": FIRST_LOOK, "quick": QUICK, "detailed": QUESTIONS}[form]
    snap = {"answers": answers, "profile": PROFILE, "today": TODAY, "version": R.question_set_version()}
    result = R.run(form, qs, snap)
    sid = fake_db.save_submission(user["id"], form, result, len(qs), snapshot=snap)
    if when:
        fake_db.SUBS[-1]["submitted_at"] = when
    return sid


def open_dashboard(user: dict, tab: str | None = None, form: str | None = None) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    if form:
        at.session_state["result_pick"] = form
    if tab:
        at.session_state[f"tabs_{form or 'first'}"] = tab
    at.switch_page("app_pages/result.py").run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def html(at: AppTest) -> str:
    return " ".join(str(h.proto.body) for h in at.get("html"))


def test_your_result_tab_first_look():
    u = make_user()
    submit(u, "first", first_look({"S01", "S02", "S03", "S04", "S05"}))
    at = open_dashboard(u)
    h = html(at)
    assert "Finding" not in h and "You meet 5 of 10 items" not in h  # the written finding is not on the page
    assert "Scored on 10 questions." in h
    assert "Critical check not available" in h
    assert "Backed by details" not in h  # Detailed only
    assert "Readiness by purpose" not in h  # not on First look
    assert [t.label for t in at.tabs] == ["Your result", "What to fix", "Progress"]  # no plan on First look
    assert any(b.label == "Start the Quick diagnostic" for b in at.button)


def test_what_to_fix_ticks_project_and_stored_answers_do_not_change():
    u = make_user()
    sid = submit(u, "first", first_look({"S01", "S02", "S03", "S08", "S09"}))
    stored = dict(fake_db.ANSWERS)
    at = open_dashboard(u, tab="What to fix")
    h = html(at)
    assert R.PROJECTION_NOTE in h
    assert "Summary of what to fix" in h and "How to fix" in h
    assert "Add a Contact page with your registered address" in h  # question 7's steps
    for gid in ("S04", "S05", "S06", "S07"):
        at.checkbox(key=f"pf_first_{sid}_{gid}").check().run()
    assert "Projected <b>90%</b>" in html(at)
    assert fake_db.ANSWERS == stored  # a projection never writes answers
    assert fake_db.SUBS[-1]["overall"] == 50  # nor the stored score


def test_no_website_shows_one_issue_holding_back_six():
    u = make_user()
    sid = submit(u, "first", first_look({q["id"] for q in FIRST_LOOK} - {"S01"}))
    at = open_dashboard(u, tab="What to fix")
    h = html(at)
    assert "Holds back 6 other items" in h
    assert "Counts as No until question 1 is Yes." in h  # dependents say why, and what to do first
    assert len([c for c in at.checkbox if c.key and c.key.startswith(f"pf_first_{sid}_")]) == 7
    dep = at.checkbox(key=f"pf_first_{sid}_S02")
    assert dep.disabled  # cannot be ticked before question 1
    at.checkbox(key=f"pf_first_{sid}_S01").check().run()
    assert not at.checkbox(key=f"pf_first_{sid}_S02").disabled


def test_suggest_route_reaches_ninety():
    u = make_user()
    submit(u, "quick", {q["id"]: {"status": "N"} for q in QUICK})
    at = open_dashboard(u, tab="What to fix", form="quick")
    at.button(key="suggest_quick").click().run()
    h = html(at)
    projected = float(h.split("Projected <b>")[1].split("%")[0])
    assert projected >= 90


def test_quick_has_plan_and_saves_only_changes():
    u = make_user()
    submit(u, "quick", {q["id"]: {"status": "N"} for q in QUICK}, when=datetime(2026, 12, 23, 10, 0))
    at = open_dashboard(u, tab="1-year plan", form="quick")
    h = html(at)
    assert "23 Dec 2026 to 22 Mar 2027" in h or "Q1 · 23 Dec 2026" in h
    assert "This plan does not reach 90%" in h  # no priorities: everything starts Unplanned
    assert fake_db.PLANS == {}  # nothing saved just by looking


def test_progress_needs_two_submissions_then_lists_changes():
    u = make_user()
    submit(u, "first", first_look({"S01"}))
    at = open_dashboard(u, tab="Progress")
    assert any("once you have submitted this form twice" in i.value for i in at.info)
    submit(u, "first", first_look({"S01", "S02", "S08"}))
    fake_db.PROFILES[u["id"]] = PROFILE
    at = open_dashboard(u, tab="Progress")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics == {"Newly met": "2", "Newly missed": "0", "Still open": "7"}


def test_another_users_submission_is_refused():
    owner, other = make_user("Asha", "Seva Trust"), make_user("Ravi", "Other NGO")
    sid = submit(owner, "first", first_look({"S01"}))
    assert fake_db.submission_snapshot(other["id"], sid) is None  # the query checks ownership
    at = open_dashboard(other)  # the other user sees no result of the owner's
    assert "No score yet" in html(at)
    # Even if a submission of another user reaches this session, the page refuses it
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = other
    at.session_state["submissions"] = fake_db.user_submissions(owner["id"])
    at.switch_page("app_pages/result.py").run()
    assert any("You do not have access to this result." in e.value for e in at.error)
    assert "Seva Trust" not in html(at)


def test_user_text_is_escaped():
    u = make_user("Asha", "<img src=x onerror=alert(1)>")
    submit(u, "first", first_look({"S01"}))
    at = open_dashboard(u)
    assert "<img src=x" not in html(at)
