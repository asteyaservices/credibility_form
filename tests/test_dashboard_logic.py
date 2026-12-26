"""Score dashboard calculations against dashboard_test_data.json (stored result + expected numbers)."""

import json
from pathlib import Path

import pytest

import dashboard_logic as D
import results as R
from questions import FIRST_LOOK, MODULES, QUESTIONS, QUICK_IDS

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "dashboard_test_data.json").read_text(encoding="utf-8"))
ITEMS = D.load_items()
QS = {"first": FIRST_LOOK, "quick": [q for q in QUESTIONS if q["id"] in QUICK_IDS], "detailed": QUESTIONS}
FORMS = ["detailed", "quick", "first"]


def run(form: str, result: dict | None = None) -> dict:
    return D.analyse(form, result or DATA[form]["result"], QS[form], MODULES, ITEMS)


def test_items_csv_covers_every_question():
    assert len(ITEMS) == 190
    assert {q["id"] for q in QUESTIONS} | {q["id"] for q in FIRST_LOOK} == set(ITEMS)


@pytest.mark.parametrize("form", FORMS)
def test_status_counts(form):
    assert run(form)["status_counts"] == DATA[form]["expected"]["status_counts"]


@pytest.mark.parametrize("form", FORMS)
def test_areas(form):
    got = [{"id": c["id"], "name": c["name"], "percent": c["percent"], "in_place": c["in_place"],
            "applicable": c["applicable"], "actions": len(c["actions"])} for c in run(form)["areas"]]
    assert got == DATA[form]["expected"]["areas"]


@pytest.mark.parametrize("form", FORMS)
def test_growth(form):
    got = [{"group": g["group"], "actions": g["actions"], "follow_ons": g["follow_ons"], "score_after": g["score_after"]}
           for g in run(form)["growth"]]
    assert got == DATA[form]["expected"]["growth"]


@pytest.mark.parametrize("form", FORMS)
def test_every_action_in_order(form):
    want = DATA[form]["expected"]["actions"]
    got = [{"id": a["id"], "finding": a["finding"], "todo": a["todo"], "group": a["group"], "must_have": a["must_have"],
            "gain": a["gain"], "follow_on_gain": a["follow_on_gain"], "follow_ons": a["follow_ons"]}
           for a in run(form)["actions"]]
    assert [a["id"] for a in got] == [a["id"] for a in want]  # order first, for a readable failure
    assert got == want


def test_headline_numbers():
    d, q, f = run("detailed"), run("quick"), run("first")
    # Rounded down, as on Home, Admin and the CSVs (the reference page rounded half up: 66.9)
    assert (d["score_shown"], len(d["actions"])) == (66.8, 48)
    assert [g["score_after"] for g in d["growth"]] == [69.5, 74, 76.4, 80.8, 100]
    assert (q["score_shown"], len(q["actions"])) == (61.2, 12)
    assert (f["score_shown"], len(f["actions"])) == (60, 4)


# The test data was made before v1.8. v1.8 asks for the financial year of the audit (C27) and of Form 112
# (C28); the sample never gave one, so under the v1.8 engine those two are "Details to correct".
V18_NEW = {"C27": "Financial year audited is not entered", "C28": "Financial year filed is not entered"}


@pytest.mark.parametrize("form", FORMS)
def test_our_engine_on_the_saved_answers_gives_the_same_dashboard(form):
    """The adapter path the app uses: saved answers -> scoring engine -> adapt() -> analyse().
    Same as the test data except where v1.8 needs a detail the sample does not have."""
    t = DATA[form]
    engine = R.run(form, QS[form], {"answers": t["answers"], "profile": t["profile"], "today": t["today"]})
    expected = {k: ("P" if v.get("proofFailed") else v["status"]) for k, v in t["result"]["results"].items()}
    got = {k: ("P" if v.get("proofFailed") else v["status"]) for k, v in engine["results"].items()}
    changed = {k for k in got if got[k] != expected[k]}
    if form == "detailed":
        assert changed == set(V18_NEW)
        assert all(got[k] == "P" and engine["results"][k]["reason"] == why for k, why in V18_NEW.items())
    else:
        assert not changed
        d = run(form, D.adapt(engine))
        assert d["status_counts"] == t["expected"]["status_counts"]
        assert [(a["id"], a["gain"], a["follow_ons"]) for a in d["actions"]] == \
               [(a["id"], a["gain"], a["follow_ons"]) for a in t["expected"]["actions"]]


def test_summary_card_text_detailed():
    d = run("detailed")
    assert D.headline(d) == "Needs work: 8.2 points short of 75%"
    lines = dict(D.summary_lines(d))
    assert lines["Strongest"] == "Finance & Accounting, 77.4%"
    assert lines["Weakest"] == "Governance, MIS & Technology and Leadership & Strategy, 60% each"
    assert lines["Fix first"] == "80G approval, TDS returns, Income-tax return and CSR-1 registration"
    assert lines["Quick win"].startswith("5 items marked Available do not count yet")
    assert lines["Quick win"].endswith("can add up to 2.6 points")


def test_headline_bands():
    d = run("quick")
    for score, text in [(95, "High score, but 2 must-haves still to fix"), (80, "Good base: 10 points short of 90%"),
                        (61.2, "Needs work: 13.8 points short of 75%")]:
        assert D.headline({**d, "score_shown": score}) == text
    assert D.headline({**d, "score_shown": 95, "actions": []}) == "Strong on almost every point"


def test_must_have_tiles_with_expiry_notes():
    t = DATA["detailed"]
    tiles = {x["id"]: x for x in D.tiles(run("detailed"), t["answers"], t["profile"], t["today"])}
    assert list(tiles) == D.MUST_HAVE["detailed"]
    assert tiles["C04"]["note"] == "Expires 22 Apr 2027. Renewal is due now" and tiles["C04"]["due"]
    assert tiles["C11"]["note"] == "Valid until 10 Jun 2029" and not tiles["C11"]["due"]
    assert tiles["C01"]["note"] == "Available"  # its expiry date applies to Societies only; this NGO is a Trust
    assert tiles["C05"]["note"] == "Applied/Draft"
    assert tiles["C31"]["status"] == "P" and tiles["C31"]["note"] == "Acknowledgement number is not entered"


def test_expiry_note_for_other_must_haves_says_plan_the_renewal():
    q = next(x for x in QUESTIONS if x["id"] == "C11")
    v = D.validity(q, {"C11": {"info": {"k3": "2027-01-10"}}}, {"legal": "Trust"}, "2026-12-23")
    assert v == {"due": True, "text": "Expires 10 Jan 2027. Plan the renewal now"}


def test_first_look_tiles_show_all_ten_points():
    tiles = D.tiles(run("first"))
    assert len(tiles) == 10
    assert tiles[0]["note"] == "Yes" and tiles[1]["note"] == "The website was not updated in the last 30 days"


def test_no_gaps_gives_no_actions_and_no_growth():
    t = DATA["quick"]
    result = {**t["result"], "results": {k: {**v, "status": "A", "locked": False, "problems": [], "proofFailed": False}
                                         for k, v in t["result"]["results"].items()}}
    d = run("quick", result)
    assert d["actions"] == [] and d["growth"] == [] and d["score_shown"] == 100
    assert D.headline(d) == "Strong on almost every point"
    assert dict(D.summary_lines(d)) == {"Next": "Keep documents current and check again before the next renewal"}


def test_first_look_question_1_no_gives_one_action_with_six_follow_ons():
    answers = {q["id"]: {"status": "A"} for q in FIRST_LOOK}
    answers["S01"] = {"status": "N"}
    d = run("first", D.adapt(R.run("first", FIRST_LOOK, {"answers": answers, "profile": {}, "today": "2026-12-23"})))
    assert len(d["actions"]) == 1
    a = d["actions"][0]
    assert a["id"] == "S01" and a["follow_ons"] == ["S02", "S03", "S04", "S05", "S06", "S07"]
    assert d["areas"][0]["name"] == "Website" and len(d["areas"][0]["actions"]) == 1


def test_proof_problem_text_picks_the_first_kind_present():
    t = DATA["detailed"]
    res = json.loads(json.dumps(t["result"]))
    res["results"]["C02"].update(proofFailed=True, problems=[{"kind": "invalid", "msg": "Date is in the future"},
                                                             {"kind": "expired", "msg": "Valid until has passed"}])
    a = next(x for x in run("detailed", res)["actions"] if x["id"] == "C02")
    assert a["finding"] == "Trust Deed / MoA / Bye-laws: Date is in the future. Valid until has passed"
    assert a["todo"] == "Renew it, then enter the new date." and a["type"] == "Correct the details"


def test_rounding_is_half_up_for_display_only():
    assert (D.r1(66.86622), D.r1(0.25), D.r1(0.35), D.r1(74.95)) == (66.9, 0.3, 0.4, 75.0)
    assert D.some(["a", "b", "c", "d", "e"], 3) == "a, b, c and 2 more"
    assert D.some(["a", "b", "c", "d"], 3) == "a, b, c and d"  # never "and 1 more"


# ---------- Score trend ----------

def test_trend_first_score_and_changes_since_the_last_submission():
    areas = [{"id": "C", "name": "Compliance"}, {"id": "F", "name": "Finance & Accounting"}]
    one = D.trend([{"day": "2026-11-02", "score": 61.24, "areas": {"C": 50, "F": None}}], areas)
    assert one["say"] == "This is your first score. Your trend builds up each time you submit."
    assert one["rows"] == [{"Submitted on": "2 Nov 2026", "Overall": "61.2%", "Compliance": "50%",
                            "Finance & Accounting": "NA"}]
    two = D.trend([{"day": "2026-11-02", "score": 61.24, "areas": {"C": 50, "F": None}},
                   {"day": "2026-12-23", "score": 66.2, "areas": {"C": 47.4, "F": 80}}], areas)
    assert two["say"] == "Up 5 points since 2 Nov 2026."
    assert two["rows"][0] == {"Submitted on": "23 Dec 2026", "Overall": "66.2% (+5)", "Compliance": "47.4% (−2.6)",
                              "Finance & Accounting": "80%"}  # newest first; no change shown against NA
    same = D.trend([{"day": "2026-11-02", "score": 70, "areas": {}}, {"day": "2026-12-02", "score": 70, "areas": {}}], [])
    assert same["say"] == "No change since 2 Nov 2026."
    down = D.trend([{"day": "2026-11-02", "score": 71, "areas": {}}, {"day": "2026-12-02", "score": 70, "areas": {}}], [])
    assert down["say"] == "Down 1 point since 2 Nov 2026."


def test_score_number_band_and_headline_agree_at_the_boundaries():
    """74.96 must not read "75%" next to a "Below 75%" pill, nor 89.96 read "90%" with a 75-89.9 pill."""
    for raw, shown, short in ((74.96, 74.9, "short of 75%"), (89.96, 89.9, "short of 90%")):
        d = {"score_shown": D.scoring.round1(raw), "actions": []}
        assert d["score_shown"] == shown and short in D.headline(d)


def test_only_if_not_met_pair_gain_matches_the_engine():
    """C30 applies only while C29 is not met. Fixing C29 makes C30 not applicable, so the dashboard's
    gain for C29 must equal what the engine scores with C29 marked Available."""
    t = DATA["detailed"]
    answers = {**t["answers"], "C29": {"status": "N"}}  # C30 stays Available (Form 10 filed)
    snap = {"answers": answers, "profile": t["profile"], "today": t["today"]}
    before = R.run("detailed", QS["detailed"], snap)
    after = R.run("detailed", QS["detailed"], {**snap, "answers": {**answers, "C29": t["answers"]["C29"]}})
    assert before["results"]["C30"]["status"] == "A" and after["results"]["C30"]["status"] == "X"
    d = run("detailed", D.adapt(before))
    c29 = next(a for a in d["actions"] if a["id"] == "C29")
    engine_gain = run("detailed", D.adapt(after))["score"] - d["score"]  # unrounded scores of both engine runs
    assert c29["own"] == pytest.approx(engine_gain)
