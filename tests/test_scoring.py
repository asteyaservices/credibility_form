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


@pytest.mark.parametrize("form", ["quick", "detailed"])
def test_existing_scores_unchanged(form):
    old = _baseline_engine()
    questions = QUICK if form == "quick" else QUESTIONS
    rng = random.Random(7)
    for _ in range(150):
        answers, profile = _random_answers(rng, questions), _random_profile(rng)
        a = old.evaluate(questions, MODULES, answers, profile, TODAY, proof=form == "detailed")
        b = scoring.evaluate(questions, MODULES, answers, profile, TODAY, proof=form == "detailed")
        assert {k: v["status"] for k, v in a["results"].items()} == {k: v["status"] for k, v in b["results"].items()}
        assert [(m["met"], m["applicable"]) for m in a["modules"]] == [(m["met"], m["applicable"]) for m in b["modules"]]
        old_raw = sum(m["marks"] for m in a["modules"] if m["marks"] is not None)
        n = sum(1 for m in a["modules"] if m["marks"] is not None)
        assert b["raw"] == pytest.approx(old_raw / (n * 12.5) * 100 if n else 0.0)
        # Shown values differ only by rounding down instead of to nearest
        assert b["overall"] <= a["overall"] and a["overall"] - b["overall"] < 0.1 + 1e-9


def test_existing_first_look_scores_unchanged():
    old = _baseline_engine()
    rng = random.Random(3)
    for _ in range(200):
        answers = {q["id"]: {"status": rng.choice(["A", "N", None]), "link": rng.choice(["", "x.org"])} for q in FIRST_LOOK}
        a, b = old.evaluate_first(FIRST_LOOK, answers), scoring.evaluate_first(FIRST_LOOK, answers)
        assert a["overall"] == b["overall"]  # multiples of 10: rounding cannot differ
        assert [g["id"] for g in a["gaps"]] == [g["id"] for g in b["gaps"]]
