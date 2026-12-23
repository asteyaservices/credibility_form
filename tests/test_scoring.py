"""Scoring engine: the rules that must not change, and proof that existing scores did not change."""

import importlib.util
import random
import subprocess
import sys

import pytest

import scoring
from conftest import FIRST_LOOK, PROFILE, QUESTIONS, QUICK, ROOT, TODAY, first_look
from questions import MODULES

BASELINE_COMMIT = "04dd521"  # the last commit before the results method


def test_first_look_five_of_ten():
    r = scoring.evaluate_first(FIRST_LOOK, first_look({"S01", "S02", "S03", "S08", "S09"}))
    assert r["overall"] == 50.0
    assert r["band"] == "low"


def test_no_website_counts_questions_two_to_seven_as_no():
    r = scoring.evaluate_first(FIRST_LOOK, first_look({q["id"] for q in FIRST_LOOK} - {"S01"}))
    assert all(r["results"][f"S0{i}"]["status"] == "N" for i in range(2, 8))
    assert r["overall"] == 30.0


def test_detailed_one_leadership_gap_scores_98_75():
    fixed = {q["id"] for q in QUESTIONS} - {"L03"}  # every other parameter Available with correct details
    r = scoring.evaluate(QUESTIONS, MODULES, {"L03": {"status": "N"}}, PROFILE, TODAY, proof=True, fixed=fixed)
    assert r["raw"] == pytest.approx(98.75)
    assert r["overall"] == 98.7  # shown rounded down
    assert r["band"] == "high"


def test_quick_one_mis_gap():
    mis = [q["id"] for q in QUICK if q["module"] == "M"]
    assert len(mis) == 2
    fixed = {q["id"] for q in QUICK} - {mis[0]}
    r = scoring.evaluate(QUICK, MODULES, {mis[0]: {"status": "N"}}, PROFILE, TODAY, proof=False, fixed=fixed)
    assert r["raw"] == pytest.approx(93.75)


def test_no_foreign_contribution_makes_c11_and_dependents_na():
    profile = dict(PROFILE, fc="No")
    answers = {q["id"]: {"status": "N"} for q in QUESTIONS}
    r = scoring.evaluate(QUESTIONS, MODULES, answers, profile, TODAY, proof=True)
    for qid in ["C11", "C12", "C14", "C15", "C16", "C17", "C18", "C19", "C20", "F20", "F23"]:
        assert r["results"][qid]["status"] == "X", qid
    assert not {"C11", "C12", "C14", "C20", "F20", "F23"} & {g["id"] for g in r["gaps"]}


def test_expired_document_scores_zero():
    q = next(q for q in QUESTIONS if any(f["type"] in ("e", "eo") for f in q.get("fields", [])))
    info = {f["key"]: ("2020-01-01" if f["type"] in ("e", "eo") else "x") for f in q["fields"]}
    r = scoring.evaluate(QUESTIONS, MODULES, {q["id"]: {"status": "A", "info": info}}, PROFILE, TODAY, proof=True)
    res = r["results"][q["id"]]
    assert res["status"] == "N" and res["proofFailed"]
    assert "expired" in {p["kind"] for p in res["problems"]}


def test_late_date_still_scores_zero_but_is_tagged():
    """The late-date rule is still open: the score is unchanged (0) and the problem is tagged "late"."""
    info = {"k1": "ABC", "k2": "2026-01-01", "k3": "2026-03-30"}  # FC-6A filed 88 days after the change
    r = scoring.evaluate(QUESTIONS, MODULES, {"C16": {"status": "A", "info": info}}, PROFILE, TODAY, proof=True,
                         fixed={"C11"})  # C16 follows C11
    res = r["results"]["C16"]
    assert res["status"] == "N"
    assert "late" in {p["kind"] for p in res["problems"]}


def test_display_rounds_down_and_band_uses_unrounded():
    assert scoring.round1(89.96) == 89.9
    assert scoring.band(89.96) == "mid"
    assert scoring.round1(90.0) == 90.0
    assert scoring.band(89.99999999999999) == "high"  # float noise for an exact 90


# ---------- Existing scores do not change ----------

def _baseline_engine():
    """scoring.py as it was before this change, from git. Skipped where git or the commit is unavailable."""
    try:
        src = subprocess.run(["git", "show", f"{BASELINE_COMMIT}:scoring.py"], cwd=ROOT, capture_output=True,
                             text=True, check=True, encoding="utf-8").stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"git commit {BASELINE_COMMIT} is not available")
    spec = importlib.util.spec_from_loader("scoring_before", loader=None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scoring_before"] = mod
    exec(src, mod.__dict__)  # noqa: S102 - our own file from our own repository
    return mod


VALUES = ["", "2025-04-01", "2026-12-01", "2030-01-01", "1999-01-01", "abc", "0", "5", "19", "21", "150", "100000",
          "AAATA1234A", "ABCD12345E", "27AAATA1234A1Z5", "2025-26", "2025", "https://x.org", "a@b.in", "none"]


def _random_answers(rng: random.Random, questions: list[dict]) -> dict:
    out = {}
    for q in questions:
        status = rng.choice(["A", "A", "A", "N", "D", "X", None])
        info = {f["key"]: rng.choice(VALUES + (f.get("options") or [])) for f in q.get("fields", [])}
        out[q["id"]] = {"status": status, "naReason": rng.choice(["", "Not relevant"]), "info": info}
    return out


def _random_profile(rng: random.Random) -> dict:
    return {"legal": rng.choice(["Trust", "Society", "Section 8 company"]), "employees": rng.choice([5, 15, 25]),
            "fc": rng.choice(["Yes", "No"]), "gst": rng.choice(["Yes", "No"]), "adviser": rng.choice(["Yes", "No"])}


# ---------- Same results as the v1.8 preview's own engine ----------

V18_HTML = ROOT / "Credibility Assessment Web Forms Preview v1.8.html"
# Two checks the app kept from the earlier review, which the v1.8 preview does not make. They only reject
# figures that cannot be true (a part above its total, a percentage above 100).
APP_ONLY = ("which is more than", "cannot be above 100")


def _v18_engine_js(tmp_path) -> str:
    if not V18_HTML.exists():
        pytest.skip("the v1.8 preview file is not in the project")
    html = V18_HTML.read_text(encoding="utf-8")
    start = html.index("// Scoring rules.")
    js = html[start:html.index("</script>", start)]
    path = tmp_path / "engine.js"
    path.write_text(js, encoding="utf-8")
    return str(path)


def _timed_info(rng: random.Random, q: dict, today: str) -> dict:
    """Dates on both sides of the parameter's time limit."""
    from datetime import date, timedelta

    def near(d: str, spread: int) -> str:
        return (date.fromisoformat(d) + timedelta(days=rng.randint(-spread, spread))).isoformat()

    t = q["time"]
    if t["kind"] == "due":
        y = scoring.latest_due(q, today)
        y = rng.choice([y, scoring._next_year(y), str(int(y[:4]) - 1) + ("" if len(y) == 4 else f"-{int(y[5:]) - 1:02d}")])
        return {t["year"]: y, t["date"]: near(scoring.due_date(q, y), 40)}
    a = near(today, 300)
    days = t.get("days") or 30
    return {t["from"]: a, t["to"]: near(scoring.add_days(a, days), days + 5)}


@pytest.mark.parametrize("form", ["quick", "detailed"])
def test_same_results_as_the_v18_preview_engine(form, tmp_path):
    """Random answers through the v1.8 JavaScript engine (Node) and ours: same status and reason for every
    parameter, except the two checks in APP_ONLY. Dates are put around each time limit."""
    import json
    import shutil

    if not shutil.which("node"):
        pytest.skip("Node.js is not installed")
    engine = _v18_engine_js(tmp_path)
    questions = QUICK if form == "quick" else QUESTIONS
    rng = random.Random(11)
    cases = []
    for _ in range(60):
        today = rng.choice(["2026-12-23", "2026-06-01", "2027-01-31", "2026-10-31"])
        answers = _random_answers(rng, questions)
        for q in questions:
            if q.get("time") and answers[q["id"]]["status"] == "A" and rng.random() < .8:
                answers[q["id"]]["info"].update(_timed_info(rng, q, today))
        cases.append({"today": today, "profile": {k: str(v) for k, v in _random_profile(rng).items()}, "answers": answers})
    (tmp_path / "in.json").write_text(json.dumps({"questions": questions, "modules": MODULES, "cases": cases,
                                                  "proof": form == "detailed"}), encoding="utf-8")
    runner = tmp_path / "run.js"
    runner.write_text(
        "const E = require(process.argv[2]), fs = require('fs'), d = JSON.parse(fs.readFileSync(process.argv[3]));\n"
        "fs.writeFileSync(process.argv[4], JSON.stringify(d.cases.map(c => Object.fromEntries(Object.entries(\n"
        "  E.evaluate({questions: d.questions, modules: d.modules, answers: c.answers, profile: c.profile,\n"
        "              today: c.today, proof: d.proof}).results).map(([k, v]) => [k, [v.status, v.reason]])))));\n",
        encoding="utf-8")
    subprocess.run(["node", str(runner), engine, str(tmp_path / "in.json"), str(tmp_path / "out.json")], check=True)
    theirs = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    late = 0
    for c, js in zip(cases, theirs):
        ours = scoring.evaluate(questions, MODULES, c["answers"], c["profile"], c["today"], proof=form == "detailed")
        for qid, (status, reason) in js.items():
            r = ours["results"][qid]
            if any(x in (r["reason"] or "") for x in APP_ONLY):
                continue
            assert (r["status"], (r["reason"] or "").replace(",", "")) == (status, (reason or "").replace(",", "")), \
                (c["today"], qid)
            late += "due date" in (reason or "") or "days before the meeting" in (reason or "")
    if form == "detailed":  # Quick checks no key details, so it has no time limits
        assert late > 20  # the time limits were really exercised


def test_due_date_rules():
    """C31 income-tax return: due 31 Oct after the financial year; the year must be the latest one due."""
    q = next(x for x in QUESTIONS if x["id"] == "C31")
    t = q["time"]
    on_time = {t["year"]: "2025-26", t["date"]: "2026-10-30"}
    assert scoring.timing(q, on_time, "2026-12-23") is None
    late = scoring.timing(q, {**on_time, t["date"]: "2026-11-02"}, "2026-12-23")
    assert late["kind"] == "late" and "after the due date 31 Oct 2026" in late["msg"]
    old_year = scoring.timing(q, {t["year"]: "2024-25", t["date"]: "2025-10-01"}, "2026-12-23")
    assert old_year["kind"] == "late" and "2025-26 was due by 31 Oct 2026" in old_year["msg"]
    # Before 31 Oct 2026 the latest year due is still 2024-25
    assert scoring.timing(q, {t["year"]: "2024-25", t["date"]: "2025-10-01"}, "2026-06-01") is None
    early = scoring.timing(q, {t["year"]: "2025-26", t["date"]: "2026-02-01"}, "2026-12-23")
    assert early["kind"] == "invalid" and "before the end of 2025-26" in early["msg"]


def test_between_two_dates_rules():
    g13 = next(x for x in QUESTIONS if x["id"] == "G13")  # notice 8 days before the meeting
    t = g13["time"]
    assert scoring.timing(g13, {t["from"]: "2026-05-01", t["to"]: "2026-05-09"}, TODAY) is None
    assert "less than 8 days" in scoring.timing(g13, {t["from"]: "2026-05-01", t["to"]: "2026-05-08"}, TODAY)["msg"]
    g15 = next(x for x in QUESTIONS if x["id"] == "G15")  # minutes within 7 working days
    t = g15["time"]
    assert scoring.timing(g15, {t["from"]: "2026-05-01", t["to"]: "2026-05-12"}, TODAY) is None  # Fri + 7 workdays
    assert scoring.timing(g15, {t["from"]: "2026-05-01", t["to"]: "2026-05-13"}, TODAY)["kind"] == "late"
    assert scoring.add_month("2026-01-31") == "2026-02-28" and scoring.add_month("2026-12-15") == "2027-01-15"
    c52 = next(x for x in QUESTIONS if x["id"] == "C52")  # ADT-1: 15 days, 30 for the first auditor
    t = c52["time"]
    base = {t["from"]: "2026-04-01", t["to"]: "2026-04-25"}
    assert scoring.timing(c52, {**base, t["option"]: "First auditor after incorporation"}, TODAY) is None
    assert scoring.timing(c52, {**base, t["option"]: "Appointed or re-appointed at AGM"}, TODAY)["kind"] == "late"


def test_key_details_saved_before_v18_move_to_the_new_fields():
    old = {"k1": "2026-07-20", "k2": "UDIN123"}  # C27 before v1.8: audit date, UDIN
    new = scoring.upgrade_info("C27", old)
    assert new == {"k2": "2026-07-20", "k3": "UDIN123"} and old == {"k1": "2026-07-20", "k2": "UDIN123"}
    assert scoring.upgrade_info("C27", {**new, "k1": "2025-26"}) == {**new, "k1": "2025-26"}  # v1.8 layout: kept
    assert scoring.upgrade_info("C06", {"k1": "ACK1", "k2": "2026-05-10"}) == {"k1": "ACK1", "k3": "2026-05-10"}
    assert scoring.upgrade_info("C52", {"k1": "SRN", "k2": "2026-04-01", "k3": "2026-04-10"}) == {"k1": "SRN", "k4": "2026-04-10"}
    assert scoring.upgrade_info("C43", {"k1": "2026-01-20", "k2": "IN-9"}) == {"k2": "2026-01-20", "k3": "IN-9"}
    once = scoring.upgrade_answers({"C28": {"status": "A", "info": {"k1": "A1", "k2": "2026-09-01"}}})
    assert scoring.upgrade_answers(once) == once  # twice changes nothing
    assert scoring.upgrade_info("C01", {"k1": "2026-01-01"}) == {"k1": "2026-01-01"}  # other parameters untouched


def test_existing_first_look_scores_unchanged():
    old = _baseline_engine()
    rng = random.Random(3)
    for _ in range(200):
        answers = {q["id"]: {"status": rng.choice(["A", "N", None]), "link": rng.choice(["", "x.org"])} for q in FIRST_LOOK}
        a, b = old.evaluate_first(FIRST_LOOK, answers), scoring.evaluate_first(FIRST_LOOK, answers)
        assert a["overall"] == b["overall"]  # multiples of 10: rounding cannot differ
        assert [g["id"] for g in a["gaps"]] == [g["id"] for g in b["gaps"]]


def test_charitable_purposes_take_several_choices():
    """C03's purposes are a multi-select, saved as the choices joined by scoring.MULTI_SEP."""
    from questions import QUESTIONS
    f = next(f for q in QUESTIONS if q["id"] == "C03" for f in q["fields"] if f["key"] == "k2")
    assert f["multi"] and f["type"] == "s"
    check = lambda v: scoring.check_field(f, v, "2026-12-23")
    two = scoring.MULTI_SEP.join(["Education", "Medical relief"])
    assert check("Education") is None and check(two) is None
    assert check("Education; Cricket") and check("Cricket")
