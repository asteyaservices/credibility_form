"""results.py: the brief's cases for issues, action types, Critical check, finding, readiness and the plan."""

import copy
import re
from datetime import date

import pytest

import results as R
import scoring
from conftest import FIRST_LOOK, PROFILE, QUESTIONS, QUICK, analyse, first_look, snap, with_priorities

pytestmark = pytest.mark.usefixtures("no_bank")


# ---------- First look ----------

def test_first_look_five_of_ten_projects_to_ninety_with_four_ticks():
    yes = {"S01", "S02", "S03", "S08", "S09"}  # both main questions Yes, so the No answers are independent
    s, base, gaps, issues = analyse("first", first_look(yes))
    assert base["overall"] == 50.0 and base["band"] == "low"
    assert len(issues) == 5 and all(not i["deps"] for i in issues)
    result, kept, dropped = R.project("first", FIRST_LOOK, s, gaps, {"S04", "S05", "S06", "S07"})
    assert result["overall"] == 90.0 and result["band"] == "high"
    assert dropped == set()


def test_first_look_no_website_is_one_issue_holding_back_six():
    _, _, gaps, issues = analyse("first", first_look({q["id"] for q in FIRST_LOOK} - {"S01"}))
    assert len(gaps) == 7
    assert len(issues) == 1
    assert issues[0]["id"] == "S01"
    assert issues[0]["holds_back"] == 6
    assert issues[0]["deps"] == ["S02", "S03", "S04", "S05", "S06", "S07"]


def test_first_look_has_no_action_types():
    _, _, gaps, issues = analyse("first", first_look(set()))
    assert all(g["action"] is None for g in gaps)
    assert all(i["action"] is None for i in issues)


# ---------- Main issues and dependents ----------

def test_c11_not_available_is_one_issue_with_its_dependents_inside():
    answers = {"C11": {"status": "N"}}
    fixed_others = {q["id"] for q in QUESTIONS} - {"C11", "C12", "C13", "C14", "C15", "C16", "C17", "C18", "C19", "C20"}
    s = snap(answers)
    base = R.run("detailed", QUESTIONS, s, frozenset(fixed_others))
    # Treat every other parameter as met by giving them in the snapshot is long; use the engine's own result instead
    gaps = [g for g in R.gaps("detailed", QUESTIONS, s, base)]
    issues = R.issues("detailed", QUESTIONS, s, base, gaps)
    c11 = next(i for i in issues if i["id"] == "C11")
    assert set(c11["deps"]) >= {"C12", "C14", "C15", "C16", "C17", "C18", "C19", "C20"}
    assert not any(i["id"] in c11["deps"] for i in issues)  # no dependent is an issue of its own
    assert c11["gain_all"] >= c11["gain"]


def test_no_foreign_contribution_never_shows_c11_or_dependents_as_issues():
    answers = {q["id"]: {"status": "N"} for q in QUESTIONS}
    _, base, gaps, issues = analyse("detailed", answers, profile=dict(PROFILE, fc="No"))
    fc = {"C11", "C12", "C13", "C14", "C15", "C16", "C17", "C18", "C19", "C20", "F20", "F23"}
    assert not fc & {g["id"] for g in gaps}
    assert not fc & {i["id"] for i in issues}
    assert not fc & {d for i in issues for d in i["deps"]}


def test_ticking_c29_makes_c30_na_and_recalculates():
    s, base, gaps, _ = analyse("detailed", {"C29": {"status": "N"}, "C30": {"status": "N"}})
    assert base["results"]["C30"]["status"] == "N"
    result, kept, dropped = R.project("detailed", QUESTIONS, s, gaps, {"C29", "C30"})
    assert result["results"]["C30"]["status"] == "X"
    assert (kept, dropped) == ({"C29"}, {"C30"})
    comp = next(m for m in result["modules"] if m["id"] == "C")
    base_comp = next(m for m in base["modules"] if m["id"] == "C")
    assert comp["applicable"] == base_comp["applicable"] - 1


def test_dependent_cannot_be_ticked_before_its_main():
    s, _, gaps, _ = analyse("detailed", {"C05": {"status": "N"}, "C06": {"status": "A"}, "C07": {"status": "A"}})
    by_id = {g["id"]: g for g in gaps}
    assert by_id["C06"]["reason"] == "depends"
    assert R.blocked_by(by_id["C06"], set(by_id), set()) == "C05"
    assert R.project("detailed", QUESTIONS, s, gaps, {"C06"})[1] == set()
    assert R.blocked_by(by_id["C06"], set(by_id), {"C05"}) is None
    assert R.project("detailed", QUESTIONS, s, gaps, {"C05", "C06"})[1] == {"C05", "C06"}


def test_issue_takes_highest_priority_among_its_parameters():
    qs = with_priorities(QUESTIONS, {"C05": "Low", "C07": "Critical"})
    _, _, _, issues = analyse("detailed", {"C05": {"status": "N"}}, questions=qs)
    c05 = next(i for i in issues if i["id"] == "C05")
    assert c05["priority"] == "Critical"
    assert c05["critical"] == ["C07"]
    assert issues[0]["id"] == "C05"  # Critical sorts first, whatever the marks


# ---------- Action types ----------

def _expiring_question():
    return next(q for q in QUESTIONS if not q.get("dependsOn") and not q.get("onlyIfNotMet")
                and any(f["type"] in ("e", "eo") for f in q.get("fields", [])))


def test_marked_available_but_expired_is_renew():
    q = _expiring_question()
    info = {f["key"]: ("2020-01-01" if f["type"] in ("e", "eo") else "2024-01-01" if f["type"] in ("d", "f") else "ABC")
            for f in q["fields"]}
    _, base, gaps, _ = analyse("detailed", {q["id"]: {"status": "A", "info": info}})
    g = next(g for g in gaps if g["id"] == q["id"])
    assert base["results"][q["id"]]["status"] == "N"  # scores 0
    assert g["action"] == "renew"


def test_action_types_first_match():
    _, _, gaps, _ = analyse("detailed", {"C01": {"status": "D"}, "C04": {"status": "N"}, "C10": {"status": "A", "info": {}}})
    by_id = {g["id"]: g for g in gaps}
    assert by_id["C01"]["action"] == "finish"
    assert by_id["C04"]["action"] == "start"
    assert by_id["C10"]["action"] == "fill"  # marked Available, details missing


VALID = {"t": "ABC", "d": "2026-01-01", "f": "2026-01-01", "e": "2030-01-01", "eo": "2030-01-01", "n": "5", "p": "5",
         "tot": "5", "ben": "5", "pan": "AAATA1234A", "tan": "ABCD12345E", "gst": "27AAATA1234A1Z5", "em": "a@b.in",
         "u": "https://x.org", "y": "2025-26", "yr": "2025"}


def _valid(f: dict) -> str:
    return (f.get("options") or [None])[0] or VALID[f["type"]]


def test_figure_that_fails_is_improve():
    q, f = next((q, f) for q in QUESTIONS if not q.get("dependsOn") and not q.get("onlyIfNotMet")
                for f in q.get("fields", []) if f.get("limit") and not f.get("onlyFor"))
    op, lim = f["limit"]
    bad = lim + 1000 if op in ("<", "<=") else max(lim - 1, 0)
    info = {x["key"]: str(bad) if x["key"] == f["key"] else _valid(x) for x in q["fields"]}
    _, base, gaps, _ = analyse("detailed", {q["id"]: {"status": "A", "info": info}})
    kinds = {p["kind"] for p in base["results"][q["id"]]["problems"]}
    assert "contradicts" in kinds and not kinds & {"missing", "invalid", "expired"}, base["results"][q["id"]]["problems"]
    assert next(g for g in gaps if g["id"] == q["id"])["action"] == "improve"


# ---------- Critical check, coverage, backed by details ----------

def test_critical_alert_shown_at_ninety_or_above():
    fixed = {q["id"] for q in QUESTIONS} - {"L03"}
    qs = with_priorities(QUESTIONS, {"L03": "Critical"})
    s = snap({"L03": {"status": "N"}})
    base = R.run("detailed", qs, s, frozenset(fixed))
    gaps = R.gaps("detailed", qs, s, base)
    gaps = [g for g in gaps if g["id"] == "L03"]
    check = R.critical_check(gaps, qs)
    assert base["raw"] >= 90
    assert check["open"] == ["L03"]
    assert R.critical_text(check, base["raw"]) == "98.7%, but 1 Critical item is open."


def test_critical_check_without_priorities_says_so():
    check = R.critical_check([], QUESTIONS)
    assert check["known"] is False
    assert "not set" in R.critical_text(check, 50)


def test_coverage_text():
    _, base, _, _ = analyse("detailed", {}, profile=dict(PROFILE, fc="No"))
    cov = R.coverage("detailed", QUESTIONS, base)
    assert cov["applicable"] + cov["na"] == 180
    assert R.coverage_text("detailed", cov) == f"Scored on {cov['applicable']} applicable parameters; {cov['na']} are not applicable."
    assert R.coverage_text("first", {"applicable": 10, "na": 0}) == "Scored on 10 questions."


def test_backed_by_details_detailed_only():
    q = _expiring_question()
    expired = {f["key"]: ("2020-01-01" if f["type"] in ("e", "eo") else "2024-01-01" if f["type"] in ("d", "f") else "ABC")
               for f in q["fields"]}
    s, base, _, _ = analyse("detailed", {q["id"]: {"status": "A", "info": expired}, "C04": {"status": "A", "info": {}}})
    b = R.backed_by_details("detailed", QUESTIONS, s, base)
    assert b["claimed"] == 2 and b["backed"] == 0
    s, base, _, _ = analyse("quick", {})
    assert R.backed_by_details("quick", QUICK, s, base) is None


# ---------- Written finding ----------

def _finding(form, answers, questions=None):
    s, base, gaps, issues = analyse(form, answers, questions)
    qs = questions or {"first": FIRST_LOOK, "quick": QUICK, "detailed": QUESTIONS}[form]
    route = R.route_to_target(form, qs, s, gaps, set())
    ok = R.project(form, qs, s, gaps, route)[0]["raw"] + scoring.EPS >= R.TARGET
    return R.finding(form, base, R.areas(form, base), issues, len(route) if ok else None, qs)


def test_finding_example_first_look():
    text = _finding("first", first_look({"S01", "S02", "S03", "S04", "S05"}))
    assert text[0] == "You meet 5 of 10 items, a score of 50% (below 75%)."
    assert text[1] == "Your website is your stronger area, and social media needs the most work."
    assert text[-1] == "Four more items would take you to 90%."
    assert 3 <= len(text) <= 4


def test_finding_no_gaps():
    text = _finding("first", first_look({q["id"] for q in FIRST_LOOK}))
    assert text[0] == "You meet all 10 items, a score of 100%."
    assert "Every area is fully met." in text
    assert text[-1].startswith("There is nothing left to fix")
    assert "issue" not in " ".join(text)


def test_finding_everything_missing():
    text = _finding("first", first_look(set()))
    assert text[0] == "You do not meet any of the 10 items yet, so your score is 0%."
    assert text[1] == "No area has anything in place yet."
    assert "holds back 6 other items" in text[2]
    assert text[-1].endswith("would take you to 90%.")
    text = _finding("quick", {q["id"]: {"status": "N"} for q in QUICK})
    assert text[0] == "You do not meet any of the 40 parameters yet, so your score is 0%."


def test_finding_ties_and_equal_areas():
    # Two modules at 100%, the rest lower and tied at the bottom
    answers = {q["id"]: {"status": "A" if q["module"] in ("C", "F") else "N"} for q in QUICK}
    text = _finding("quick", answers)
    assert "Compliance and Finance & Accounting are your strongest areas (100%)" in text[1]
    assert "need the most work (0%)" in text[1]
    # Every area equal (module sizes differ, so this is set up directly)
    areas = [{"id": m, "name": m, "met": 1, "applicable": 2, "raw": 50.0, "percent": 50.0} for m in "CFG"]
    text = R.finding("quick", {"raw": 50.0}, areas, [], None, QUICK)
    assert text[1] == "All your areas score the same, 50%."
    # A tie at the bottom only
    areas[0] = dict(areas[0], met=2, raw=100.0)
    text = R.finding("quick", {"raw": 66.6}, areas, [], None, QUICK)
    assert text[1] == "C is your strongest area (100%), and F and G need the most work (50%)."


def test_finding_without_priorities_is_honest_about_order():
    text = _finding("quick", {q["id"]: {"status": "N"} for q in QUICK})
    assert "With no priorities set yet, the issue worth the most marks is" in text[2]
    qs = with_priorities(QUICK, {"C04": "Critical"})
    text = _finding("quick", {q["id"]: {"status": "N"} for q in QUICK}, qs)
    assert text[2].startswith("The most important issue is C04")


# ---------- Readiness by purpose ----------

def test_readiness_shows_only_approved_rows_and_hides_foreign_funding():
    rows = [{"id": "C04", "purpose": "CSR funding", "reason": "", "approved": True},
            {"id": "C05", "purpose": "CSR funding", "reason": "", "approved": True},
            {"id": "C10", "purpose": "CSR funding", "reason": "", "approved": False},
            {"id": "C11", "purpose": "Foreign funding", "reason": "", "approved": True},
            {"id": "F06", "purpose": "Individual donors", "reason": "", "approved": False}]
    _, base, _, _ = analyse("detailed", {"C04": {"status": "A", "info": {}}, "C05": {"status": "N"}})
    out = R.readiness("detailed", QUESTIONS, base, PROFILE, rows)
    assert [p["purpose"] for p in out] == ["CSR funding", "Foreign funding"]  # donors: no approved rows
    csr = out[0]
    assert (csr["in_place"], csr["total"], csr["open"]) == (0, 2, ["C04", "C05"])  # C04 has no details: scores 0
    out = R.readiness("detailed", QUESTIONS, base, dict(PROFILE, fc="No"), rows)
    assert [p["purpose"] for p in out] == ["CSR funding"]
    assert R.readiness("first", FIRST_LOOK, base, PROFILE, rows) == []


def test_readiness_map_file_is_drafted_unapproved():
    rows = R.load_readiness()
    assert rows, "readiness_map.csv is missing"
    assert {r["purpose"] for r in rows} == set(R.PURPOSES)
    assert not any(r["approved"] for r in rows)
    ids = {q["id"] for q in QUESTIONS}
    assert all(r["id"] in ids for r in rows)


# ---------- Projection, plan, CSV, report ----------

def test_projection_leaves_stored_answers_and_score_unchanged():
    answers = {"C05": {"status": "N", "info": {}}, "C29": {"status": "N"}, "L03": {"status": "D"}}
    before = copy.deepcopy(answers)
    s, base, gaps, _ = analyse("detailed", answers)
    R.project("detailed", QUESTIONS, s, gaps, {g["id"] for g in gaps})
    R.route_to_target("detailed", QUESTIONS, s, gaps, set())
    assert answers == before
    assert R.run("detailed", QUESTIONS, s)["raw"] == base["raw"]


def test_route_to_ninety_stops_at_ninety():
    s, _, gaps, _ = analyse("quick", {q["id"]: {"status": "N"} for q in QUICK})
    chosen = R.route_to_target("quick", QUICK, s, gaps, set())
    result, kept, _ = R.project("quick", QUICK, s, gaps, chosen)
    assert result["raw"] + scoring.EPS >= 90
    assert kept == chosen
    # one fewer tick would not reach 90
    last = max(chosen, key=lambda i: [g["id"] for g in sorted(gaps, key=R.gap_order)].index(i))
    assert R.project("quick", QUICK, s, gaps, chosen - {last})[0]["raw"] < 90


def test_score_89_96_shows_89_9_in_middle_band():
    assert R.pct(89.96) == "89.9%"
    assert scoring.band(89.96) == "mid"
    assert R.marks_needed(89.96) == 0.1


def test_quarters_from_submission_date():
    q = R.quarters(date(2026, 12, 23))
    assert q[0] == (date(2026, 12, 23), date(2027, 3, 22))
    assert q[3][1] == date(2027, 12, 22)


def test_default_quarters_by_priority():
    assert [R.default_quarter({"priority": p}) for p in ["Critical", "High", "Medium", "Low", None]] == [1, 2, 3, 4, 0]


def test_question_bank_overlay(tmp_path, monkeypatch):
    bank = tmp_path / "question_bank.json"
    bank.write_text('[{"id": "C04", "priority": "critical", "evidence": "12AB order", "step": "Apply on the portal"}]',
                    encoding="utf-8")
    monkeypatch.setattr(R, "BANK_FILE", bank)
    qs = R.with_guidance(QUESTIONS)
    c04 = next(q for q in qs if q["id"] == "C04")
    assert R.priority(c04) == "Critical"
    assert c04["evidence"] == "12AB order"
    assert c04["meaning"]  # kept from questions.py when the bank has none
    assert "priority" not in next(q for q in QUESTIONS if q["id"] == "C04")  # originals untouched


def test_every_gap_has_a_fix_summary():
    answers = {"C05": {"status": "N"}, "C06": {"status": "A", "info": {}}, "C01": {"status": "D"},
               "C10": {"status": "A", "info": {}}}
    _, _, gaps, _ = analyse("detailed", answers)
    by = {g["id"]: g["fix"] for g in gaps}
    assert all(g["fix"]["headline"] for g in gaps)
    assert by["C05"]["headline"] == "Not in place yet."
    assert any(x.startswith("Keep ready as proof:") for x in by["C05"]["steps"])
    assert by["C06"]["headline"] == "Counts only once C05 is met."
    assert not any("mark it Available" in x for x in by["C06"]["steps"])  # already marked Available
    assert by["C01"]["headline"] == "Already applied for or in draft."
    assert by["C10"]["headline"] == "Marked Available, but key details are missing or wrong."
    assert any("is not entered" in x for x in by["C10"]["steps"])
    _, _, gaps, _ = analyse("first", first_look(set()))
    assert all(g["fix"]["steps"] for g in gaps)
    assert "Fix question 1 first." in next(g for g in gaps if g["id"] == "S03")["fix"]["steps"]


# ---------- Report (PDF of the Score dashboard) ----------

def _dashboard_pdf(monkeypatch, form, org="Seva Trust"):
    """The PDF of a test-data dashboard, written uncompressed so its text can be searched."""
    import json

    import dashboard_logic as D
    import report
    from conftest import ROOT

    class Plain(report._PDF):
        def __init__(self, title):
            super().__init__(title)
            self.set_compression(False)

    monkeypatch.setattr(report, "_PDF", Plain)
    t = json.loads((ROOT / "dashboard_test_data.json").read_text(encoding="utf-8"))[form]
    qs = {"first": FIRST_LOOK, "quick": QUICK, "detailed": QUESTIONS}[form]
    d = D.analyse(form, t["result"], qs, R.MODULES, D.load_items())
    pdf = report.report_pdf(d, org, "Detailed diagnostic", "23 Dec 2026", D.tiles(d, t["answers"], t["profile"], t["today"]))
    return d, pdf


def test_pdf_has_every_action_and_the_closing_line(monkeypatch):
    d, pdf = _dashboard_pdf(monkeypatch, "detailed")
    assert pdf[:5] == b"%PDF-"
    text = pdf.decode("latin-1")
    assert "Action plan" in text and "48 actions, most important first." in text
    for a in d["actions"]:  # the first words of every finding (lines may wrap later on)
        assert " ".join(a["finding"].split()[:2]) in text, a["id"]
    assert "No document has been checked." in text and "Expires 22 Apr 2027. Renewal is due now" in text


def test_pdf_carries_the_asteya_brand_on_every_page(monkeypatch):
    import report

    _, pdf = _dashboard_pdf(monkeypatch, "first")
    text = pdf.decode("latin-1")
    pages = text.count("/Type /Page\n") or text.count("/Type /Page ")
    assert report.LOTUS.exists() and "/Subtype /Image" in text  # the lotus logo is embedded
    assert text.count("(Asteya Services) Tj") >= pages  # the header name on every page
    assert "About Asteya Services" in text and "social sector" in text
    assert "https://asteyaservices.com/" in text  # the website is a link


def _combined_parts(forms=("first", "quick", "detailed")):
    import json

    import dashboard_logic as D
    from conftest import ROOT

    data = json.loads((ROOT / "dashboard_test_data.json").read_text(encoding="utf-8"))
    names = {"first": "First look", "quick": "Quick diagnostic", "detailed": "Detailed diagnostic",
             "guided": "Expert-Guided Assessment"}
    parts = {}
    for form in forms:
        t = data["detailed" if form == "guided" else form]
        qs = {"first": FIRST_LOOK, "quick": QUICK, "detailed": QUESTIONS, "guided": QUESTIONS}[form]
        d = D.analyse(form, t["result"], qs, R.MODULES, D.load_items())
        parts[form] = {"d": d, "name": names[form], "submitted": "23 Dec 2026",
                       "tiles": D.tiles(d, t["answers"], t["profile"], t["today"])}
    return parts


def _plain(monkeypatch):
    import report

    class Plain(report._PDF):
        def __init__(self, title):
            super().__init__(title)
            self.set_compression(False)

    monkeypatch.setattr(report, "_PDF", Plain)
    return report


def test_answers_that_differ_lists_only_changed_quick_questions():
    import report

    parts = _combined_parts(("quick", "detailed"))
    q, d = parts["quick"]["d"], parts["detailed"]["d"]
    diff = report.answers_that_differ(q, d)
    assert diff == [x for x in diff if q["status"][x["id"]] != d["status"][x["id"]]]
    same = set(q["status"]) - {x["id"] for x in diff}
    assert all(q["status"][k] == d["status"][k] for k in same)
    assert report.answers_that_differ(d, d) == []


def test_combined_pdf_lists_each_action_once(monkeypatch):
    report = _plain(monkeypatch)
    parts = _combined_parts()
    text = report.combined_pdf("Seva Trust", parts).decode("latin-1")
    assert "Combined report" in text and "3 assessments" in text
    assert "Online presence" in text and "Organisation" in text and "Where the Quick diagnostic differs" in text
    # First look and Detailed action plans are both in; the Quick one is not repeated.
    assert text.count("Action plan") == 2
    assert "4 actions, most important first." in text and "48 actions, most important first." in text
    assert "12 actions, most important first." not in text
    for x in report.answers_that_differ(parts["quick"]["d"], parts["detailed"]["d"]):
        assert f"({x['name']}) Tj" in text
    # The note and About box appear once, at the end.
    assert text.count("No document has been checked.") == 1 and text.count("About Asteya Services") == 1


def test_combined_pdf_without_detailed_uses_quick_and_skips_the_comparison(monkeypatch):
    report = _plain(monkeypatch)
    text = report.combined_pdf("Seva Trust", _combined_parts(("first", "quick"))).decode("latin-1")
    assert "Part 2 is the Quick diagnostic" in text and "12 actions, most important first." in text
    assert "Where the Quick diagnostic differs" not in text


def test_pdf_survives_text_outside_the_basic_font(monkeypatch):
    _, pdf = _dashboard_pdf(monkeypatch, "quick", org="सेवा ट्रस्ट – “Seva”")
    assert pdf[:5] == b"%PDF-"


def test_combined_pdf_with_expert_guided_shows_it_in_full_and_the_diagnostics_where_they_differ(monkeypatch):
    report = _plain(monkeypatch)
    parts = _combined_parts(("quick", "detailed", "guided"))
    text = report.combined_pdf("Seva Trust", parts).decode("latin-1")
    assert "Part 1 is the Expert-Guided Assessment" in text
    assert "Where the Detailed diagnostic differs" in text and "Where the Quick diagnostic differs" in text
    assert "All 180 Detailed diagnostic answers match the Expert-Guided Assessment." in text
    assert text.count("Action plan") == 1  # only the Expert-Guided one
    assert "No document has been checked." not in text
    assert "Expert-Guided Assessment is based on what you entered and the documents" in text
    assert "based only on what you entered" in text
    assert "Ask about the Expert-Guided" not in text  # no pitch to an NGO already working with Asteya


def test_single_expert_guided_pdf_says_documents_were_checked(monkeypatch):
    report = _plain(monkeypatch)
    p = _combined_parts(("guided",))["guided"]
    text = report.report_pdf(p["d"], "Seva Trust", p["name"], p["submitted"], p["tiles"],
                             documents_checked=True).decode("latin-1")
    assert "documents you uploaded for Asteya to check" in text and "No document has been checked." not in text
    assert "Ask about the Expert-Guided" not in text
