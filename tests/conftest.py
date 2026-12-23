"""Shared helpers. Run every test from the project folder with:  py -3 -m pytest"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import results as R  # noqa: E402
from questions import FIRST_LOOK, QUESTIONS, QUICK_IDS  # noqa: E402

QUICK = [q for q in QUESTIONS if q["id"] in QUICK_IDS]
# Nothing made NA by the profile except what cannot be avoided: a Society has no Section 8 parameters (C50-C52)
PROFILE = {"legal": "Society", "employees": 25, "fc": "Yes", "gst": "Yes", "adviser": "Yes"}
TODAY = "2026-12-23"
FORM_QUESTIONS = {"first": FIRST_LOOK, "quick": QUICK, "detailed": QUESTIONS}


def snap(answers: dict, profile: dict | None = None) -> dict:
    return {"answers": answers, "profile": profile or PROFILE, "today": TODAY}


def first_look(yes: set[str]) -> dict:
    return {q["id"]: {"status": "A" if q["id"] in yes else "N", "link": "https://example.org"} for q in FIRST_LOOK}


def analyse(form: str, answers: dict, questions: list[dict] | None = None, profile: dict | None = None):
    """(snapshot, result, gaps, issues) as the dashboard computes them."""
    questions = questions or FORM_QUESTIONS[form]
    s = snap(answers, profile)
    base = R.run(form, questions, s)
    gaps = R.gaps(form, questions, s, base)
    return s, base, gaps, R.issues(form, questions, s, base, gaps)


def with_priorities(questions: list[dict], prio: dict[str, str]) -> list[dict]:
    """Copies of the questions with some priorities set (the app has none until question_bank.json arrives)."""
    return [{**q, "priority": prio[q["id"]]} if q["id"] in prio else q for q in questions]


@pytest.fixture(autouse=True)
def fresh_limits():
    """Sign-in and registration limits live in memory for the whole run: start every test with none."""
    import ratelimit
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture
def no_bank(monkeypatch, tmp_path):
    """Make sure a question_bank.json in the folder does not change what a test expects."""
    monkeypatch.setattr(R, "BANK_FILE", tmp_path / "missing.json")
