"""Score dashboard pages with Streamlit's AppTest, against the in-memory fake database (no MySQL needed)."""

import json
import os
import sys
from datetime import date, datetime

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


def submit_sample(user: dict, form: str) -> int:
    """Submit the answers of dashboard_test_data.json, with its organisation details and date."""
    t = json.loads((ROOT / "dashboard_test_data.json").read_text(encoding="utf-8"))[form]
    for qid, a in t["answers"].items():
        fake_db.save_answer(user["id"], form, qid, a)
    qs = {"first": FIRST_LOOK, "quick": QUICK, "detailed": QUESTIONS}[form]
    snap = {"answers": t["answers"], "profile": t["profile"], "today": t["today"]}
    return fake_db.save_submission(user["id"], form, R.run(form, qs, snap), len(qs), snapshot=snap)


def act_rows(at: AppTest, form: str) -> list[str]:
    return [b.key.removeprefix(f"upd_{form}_") for b in at.button if b.key and b.key.startswith(f"upd_{form}_")]


def test_detailed_dashboard_shows_every_section_in_order():
    u = make_user()
    submit_sample(u, "detailed")
    at = open_dashboard(u, form="detailed")
    h = html(at)
    order = ["Score dashboard", "66.2%", "Below 75%", "Needs work: 8.8 points short of 75%", "Must-have documents",
             "Expires 22 Apr 2027. Renewal is due now", "Score by dimension", "How the score can grow", "Action plan",
             "All answers"]
    assert all(x in h for x in order), [x for x in order if x not in h]
    assert [h.index(x) for x in order] == sorted(h.index(x) for x in order)
    assert "Seva Trust, submitted" in h and "50 actions, most important first." in h
    assert [c.key for c in at.get("plotly_chart")] == ["trend_detailed", "growth_detailed"]
    assert len(act_rows(at, "detailed")) == 10  # the first 10
    assert [e.label for e in at.expander if e.label.startswith("Compliance:")] == ["Compliance: 25 of 38 Available"]
    assert [b.key for b in at.get("download_button")] == ["dl_pdf_detailed"]
    assert at.button(key="update_answers_detailed").label == "Update score"
    assert any("No document has been checked." in c.value for c in at.caption)


def test_show_all_and_see_actions_filter_the_plan():
    u = make_user()
    submit_sample(u, "detailed")
    at = open_dashboard(u, form="detailed")
    at.button(key="dash_more_detailed").click().run()
    assert len(act_rows(at, "detailed")) == 50
    at.button(key="dash_more_detailed").click().run()
    assert len(act_rows(at, "detailed")) == 10
    at.button(key="see_detailed_H").click().run()  # Human Resource: 5 actions
    assert at.session_state["dash_area_detailed"] == "H"
    assert len(act_rows(at, "detailed")) == 5 and "5 actions, most important first." in html(at)
    import dashboard_logic as D
    t = json.loads((ROOT / "dashboard_test_data.json").read_text(encoding="utf-8"))["detailed"]
    want = [a["id"] for a in t["expected"]["actions"] if a["id"].startswith("H") and a["group"] == "details"]
    assert want  # the sample has at least one Human Resource detail to correct
    at.selectbox(key="dash_type_detailed").select("details").run()
    assert act_rows(at, "detailed") == want
    assert D.GROUPS["details"] in html(at)


def test_first_look_has_no_growth_chart_and_shows_all_ten_points():
    u = make_user()
    submit_sample(u, "first")
    at = open_dashboard(u, form="first")
    h = html(at)
    assert "What a donor finds online" in h and "How the score can grow" not in h
    assert [c.key for c in at.get("plotly_chart")] == ["trend_first"]  # the trend, but no growth chart
    assert act_rows(at, "first") == ["S02", "S03", "S05", "S09"]
    assert [s.key for s in at.selectbox] == ["dash_area_first"]  # no Type filter
    assert "60%" in h


def test_first_look_question_1_no_is_one_action_with_its_follow_ons():
    u = make_user()
    submit(u, "first", first_look({q["id"] for q in FIRST_LOOK} - {"S01"}))
    at = open_dashboard(u)
    assert act_rows(at, "first") == ["S01"]
    assert "1 action, most important first." in html(at)
    assert "Then: " in html(at)


def test_no_gaps_shows_no_action_plan():
    u = make_user()
    submit(u, "quick", {q["id"]: {"status": "A", "info": {}} for q in QUICK})
    at = open_dashboard(u, form="quick")
    h = html(at)
    assert "100%" in h and "Strong on almost every point" in h
    assert "Action plan" not in h and not act_rows(at, "quick")
    assert [c.key for c in at.get("plotly_chart")] == ["trend_quick"]


def test_update_this_answer_opens_the_form_at_that_question():
    u = make_user()
    submit_sample(u, "quick")
    at = open_dashboard(u, form="quick")
    qid = act_rows(at, "quick")[0]
    at.button(key=f"upd_quick_{qid}").click().run()
    assert not at.exception
    assert at.session_state["form_choice"] == "quick"
    assert at.session_state["section_quick"] == next(q["module"] for q in QUICK if q["id"] == qid)


def test_form_switch_shows_each_submitted_form_with_its_score():
    u = make_user()
    submit_sample(u, "first")
    submit_sample(u, "quick")
    at = open_dashboard(u, form="quick")
    assert "61.2%" in html(at)
    assert at.session_state["result_pick"] == "quick"
    # Two forms submitted: the combined PDF is offered next to this form's PDF (one form: only its own,
    # see the detailed dashboard test). The combined PDF itself is tested in test_results.py.
    assert [b.key for b in at.get("download_button")] == ["dl_pdf_quick", "dl_pdf_combined"]


def test_another_users_submission_is_refused():
    owner, other = make_user("Asha", "Seva Trust"), make_user("Ravi", "Other NGO")
    sid = submit(owner, "first", first_look({"S01"}))
    assert fake_db.submission_snapshot(other["id"], sid) is None  # the query checks ownership
    at = open_dashboard(other)  # the other user sees no result of the owner's
    assert "No form is submitted yet." in " ".join(m.value for m in at.markdown)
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


def open_home(user: dict) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_home_new_user_has_no_score_and_start_buttons():
    at = open_home(make_user())
    page = html(at)
    assert "0 of 4" in page and "No score yet" in page
    assert [b.label for b in at.button if b.key and b.key.startswith("go_")] == ["Start"] * 3
    assert not [b for b in at.button if b.key == "hm_latest"]


def test_home_score_card_opens_the_dashboard():
    user = make_user()
    submit(user, "first", first_look({"S01", "S02", "S03"}))
    at = open_home(user)
    page = html(at)
    assert "1 of 4" in page and "latest score" in page and "Submitted on" in page
    at.button(key="hm_latest").click().run()
    assert not at.exception
    assert at.session_state["form_choice"] == "first"
    assert any(b.key == "dl_pdf_first" for b in at.get("download_button"))  # the Score dashboard was drawn


def test_answering_keeps_the_open_section_and_list_buttons_switch_it():
    """Section list labels carry live counts; answering must never move the page to another section.
    (It used to be a radio, which lost its selection when a label changed and fell back to Organisation details.)"""
    user = make_user()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.session_state["form_choice"] = "quick"
    at.switch_page("app_pages/assessment.py").run()
    assert not at.radio, "section list must not be a radio"
    at.button(key="nav_quick_C").click().run()
    for qid, val in [("C04", "N"), ("C05", "A"), ("C06", "A"), ("C06", "N"), ("C22", "D")]:
        at.button_group(key=f"quick_{qid}_status").set_value(val).run()
        assert not at.exception
        assert at.session_state["section_quick"] == "C", qid
    assert "4 of 12 answered" in html(at)
    at.button(key="nav_quick_F").click().run()
    assert at.session_state["section_quick"] == "F"


def test_first_look_question_1_no_locks_its_follow_ups():
    """As in the HTML form: with question 1 = No, questions 2-7 count as No and offer no answer."""
    user = make_user()
    fake_db.save_answer(user["id"], "first", "S01", {"status": "N"})
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.session_state["form_choice"] = "first"
    at.switch_page("app_pages/assessment.py").run()
    assert not at.exception
    keys = {b.key for b in at.button_group}
    assert "first_S01_status" in keys and "first_S08_status" in keys
    assert not keys & {f"first_S0{i}_status" for i in range(2, 8)}
    assert html(at).count("Counted as No") >= 6


def test_sign_in_sets_cookie_and_sign_out_ends_the_session():
    import ui
    user = make_user()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    token = fake_db.create_session(user["id"])
    at.session_state["_session_token"] = token
    at.run()
    assert fake_db.session_user(token)["id"] == user["id"]
    next(b for b in at.button if b.label == "Sign out").click().run()
    assert not at.exception
    assert at.session_state["user"] is None
    assert fake_db.session_user(token) is None  # the token can no longer sign anyone in
    assert ui.COOKIE == "asteya_session"


def test_score_trend_shows_every_submission_of_the_form():
    u = make_user()
    submit(u, "first", first_look({"S01", "S02"}), when=datetime(2026, 11, 2, 10, 0))
    submit(u, "first", first_look({"S01", "S02", "S03", "S08"}), when=datetime(2026, 12, 23, 10, 0))
    at = open_dashboard(u, form="first")
    h = html(at)
    assert "Your score trend" in h and "Up 20 points since 2 Nov 2026." in h
    table = at.dataframe[0].value
    assert list(table["Submitted on"]) == ["23 Dec 2026", "2 Nov 2026"]
    assert list(table["Overall"]) == ["40% (+20)", "20%"]


def test_charitable_purposes_is_a_multi_select_and_saves_every_choice():
    import scoring
    user = make_user()
    fake_db.save_answer(user["id"], "detailed", "C03", {"status": "A"})
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.session_state["form_choice"] = "detailed"
    at.switch_page("app_pages/assessment.py").run()
    at.button(key="nav_detailed_C").click().run()
    ms = at.multiselect(key="detailed_C03_k2")
    assert ms.label.startswith("Charitable purposes") and len(ms.options) == 7
    ms.set_value(["Education", "Medical relief"]).run()
    assert not at.exception
    saved = fake_db.load_answers(user["id"], "detailed")["C03"]["info"]["k2"]
    assert saved == scoring.MULTI_SEP.join(["Education", "Medical relief"])
    assert [m.key for m in at.multiselect] == ["detailed_C03_k2"]  # the other dropdowns stay single-choice


def open_detailed(user: dict, section: str = "C") -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["user"] = user
    at.session_state["form_choice"] = "detailed"
    at.switch_page("app_pages/assessment.py").run()
    at.button(key=f"nav_detailed_{section}").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def saved_detail(user: dict, qid: str, key: str) -> str:
    return fake_db.load_answers(user["id"], "detailed").get(qid, {}).get("info", {}).get(key, "")


def test_dates_are_day_month_year_boxes_with_years_back_to_1850():
    user = make_user()
    fake_db.save_answer(user["id"], "detailed", "C01", {"status": "A"})
    at = open_detailed(user)
    this = date.today().year
    assert not at.get("date_input")  # no calendar left in the forms: it listed only 20 years
    years = at.selectbox(key="detailed_C01_k2_yy")
    assert years.options[0] == str(this) and years.options[-1] == "1850"  # newest first, back to 1850
    assert at.selectbox(key="detailed_C01_k2_mm").options[7] == "Aug"
    at.selectbox(key="detailed_C01_k2_dd").set_value(15).run()
    at.selectbox(key="detailed_C01_k2_mm").set_value(8).run()
    assert saved_detail(user, "C01", "k2") == ""  # not saved until the year is chosen too
    assert "Also choose the year to save this date." in html(at)
    at.selectbox(key="detailed_C01_k2_yy").set_value(1950).run()
    assert not at.exception
    assert saved_detail(user, "C01", "k2") == "1950-08-15"
    assert "Also choose" not in html(at)
    expiry = at.selectbox(key="detailed_C01_k3_yy")  # expiry dates: from 5 years ago to 30 ahead, oldest first
    assert expiry.options[0] == str(this - 5) and expiry.options[-1] == str(this + 30)


def test_a_day_the_month_does_not_have_is_not_saved():
    user = make_user()
    fake_db.save_answer(user["id"], "detailed", "C01", {"status": "A"})
    fake_db.save_detail(user["id"], "detailed", "C01", "k2", "2023-02-15")
    at = open_detailed(user)
    at.selectbox(key="detailed_C01_k2_dd").set_value(31).run()
    assert saved_detail(user, "C01", "k2") == ""  # the score never counts a date the boxes do not show
    assert "February 2023 has only 28 days." in html(at)
    at.selectbox(key="detailed_C01_k2_dd").set_value(28).run()
    assert saved_detail(user, "C01", "k2") == "2023-02-28"
    assert "has only" not in html(at)


def test_saved_dates_outside_the_year_lists_still_show():
    user = make_user()
    fake_db.save_answer(user["id"], "detailed", "C01", {"status": "A"})
    fake_db.save_detail(user["id"], "detailed", "C01", "k2", "2099-01-01")  # a past date that is in the future
    fake_db.save_detail(user["id"], "detailed", "C01", "k3", "2150-06-30")  # an expiry far beyond the list
    at = open_detailed(user)
    assert at.selectbox(key="detailed_C01_k2_yy").value == 2099
    assert at.selectbox(key="detailed_C01_k3_yy").value == 2150
    assert "Registration date is in the future" in " ".join(w.value for w in at.warning)


def test_does_not_expire_empties_and_locks_the_date_boxes():
    user = make_user()
    fake_db.save_answer(user["id"], "detailed", "C35", {"status": "A"})
    fake_db.save_detail(user["id"], "detailed", "C35", "k3", "2030-05-01")
    at = open_detailed(user)
    assert at.selectbox(key="detailed_C35_k3_yy").value == 2030
    at.checkbox(key="detailed_C35_k3_none").check().run()
    assert saved_detail(user, "C35", "k3") == "none"
    off = [at.selectbox(key=f"detailed_C35_k3_{p}_off") for p in ("dd", "mm", "yy")]
    assert all(b.disabled and b.value is None for b in off)
    at.checkbox(key="detailed_C35_k3_none").uncheck().run()
    assert saved_detail(user, "C35", "k3") == ""
    assert [at.selectbox(key=f"detailed_C35_k3_{p}").value for p in ("dd", "mm", "yy")] == [None] * 3


def test_saved_values_the_boxes_cannot_show_are_named_not_fatal():
    user = make_user()
    fake_db.save_answer(user["id"], "detailed", "C03", {"status": "A"})
    fake_db.save_detail(user["id"], "detailed", "C03", "k2", "Education; Cricket")  # old or renamed option
    fake_db.save_answer(user["id"], "detailed", "C29", {"status": "A"})
    fake_db.save_detail(user["id"], "detailed", "C29", "k2", "150")  # a percentage above 100 stopped the section
    at = open_detailed(user)
    assert at.multiselect(key="detailed_C03_k2").value == ["Education"]
    page = html(at)
    assert "not in the list, so not shown: Cricket." in page
    assert "The saved value 150 is not allowed here." in page
    assert at.number_input(key="detailed_C29_k2").value is None


def test_year_lists_and_real_dates():
    import ui
    this = date.today().year
    past = ui._years("d", None)
    assert past[0] == this and past[-1] == 1850 and len(past) == this - 1849
    assert ui._years("e", None) == list(range(this - 5, this + 31))
    assert ui._years("e", 2150)[-1] == 2150 and ui._years("d", 2099)[0] == 2099
    assert ui._iso(29, 2, 2024) == "2024-02-29" and ui._iso(29, 2, 2023) is None
    assert ui._iso(31, 4, 2020) is None and ui._iso(None, 4, 2020) is None
