"""The results method behind the Score dashboard.

Plain Python: no Streamlit and no database calls, so pages only display what these functions return
and the tests can call them directly. Every number comes from scoring.py, the one scoring engine.
A projection ("What if we fix this?") runs that engine again on the same saved answers with some
parameters treated as fixed; nothing here changes stored answers or the stored score.

Readings added beside the score (none of them changes it):
  A. issues        a gap whose main parameter is not itself a gap, with its dependents inside it
  B. action types  Finish, Renew, Fill in, Improve, Start (not on First look)
  C. critical      open Critical gaps, shown even at 90% or above
  D. backed        Detailed only: share of "Available" answers with complete, valid, unexpired details
  E. readiness     by purpose, from the approved rows of readiness_map.csv
  F. finding       three or four sentences built by fixed rules
  G. coverage      what the score is based on
"""

from __future__ import annotations

import calendar
import csv
import hashlib
import json
import math
from datetime import date, timedelta
from html import escape
from pathlib import Path

import scoring
from questions import FIRST_LOOK, MODULES, QUESTIONS

ROOT = Path(__file__).resolve().parent
READINESS_FILE = ROOT / "readiness_map.csv"
BANK_FILE = ROOT / "question_bank.json"

TARGET = 90.0
PRIORITIES = ["Critical", "High", "Medium", "Low"]
PRIORITY_QUARTER = {"Critical": 1, "High": 2, "Medium": 3, "Low": 4}  # default quarter in the 1-year plan
BAND_RANGE = {"high": "90% or above", "mid": "75% to 89.9%", "low": "Below 75%"}  # never colour names
# Action type -> (name, effort hint). First match wins, in this order.
ACTIONS = {
    "finish": ("Finish", "Already started"),
    "renew": ("Renew", "Had it before"),
    "fill": ("Fill in", "May need only details"),
    "improve": ("Improve", "Practice must change"),
    "start": ("Start", "Not yet in place"),
}
REASONS = {  # why a parameter scored 0, as shown on a card
    "na": "Not Available",
    "draft": "Applied-Draft",
    "missing": "Information missing or badly formed",
    "expired": "Information expired",
    "figure": "Figure does not meet the parameter",
    "late": "Date outside the time limit",
    "depends": "Depends on another parameter",
    "no": "No",
}
LATE_NOTE = ("A date is outside the time limit in this parameter. It scores 0 for now; whether a late "
             "date should score 0 is still being decided.")
PROGRESS = {"not_started": "Not started", "in_progress": "In progress", "done": "Done"}
PURPOSES = ["CSR funding", "Foreign funding", "Individual donors", "Audit or inspection"]
READINESS_NOTE = "A guide based on your answers, not a legal or funding decision."
PROJECTION_NOTE = "This is a projection. Your submitted answers have not changed."

# First look is grouped as Website (question 1 and the six that follow it) and Social media
# (question 8 and its two). The same links are the dependsOn values in questions.py.
FIRST_AREAS = [("web", "Website", [q["id"] for q in FIRST_LOOK if q["id"] == "S01" or q.get("dependsOn") == "S01"]),
               ("social", "Social media", [q["id"] for q in FIRST_LOOK if q["id"] == "S08" or q.get("dependsOn") == "S08"])]


# ---------- Question content ----------

def question_set_version() -> str:
    """Short fingerprint of the question content, stored with each submission."""
    body = json.dumps([[q["id"], q["text"]] for q in QUESTIONS + FIRST_LOOK], ensure_ascii=False)
    return hashlib.sha1(body.encode()).hexdigest()[:10]


_BANK_KEYS = {"priority": ("priority",), "meaning": ("meaning", "what_it_means"),
              "evidence": ("evidence", "evidence_needed"), "step": ("step", "immediate_step", "next_step")}
_bank_cache: dict = {}


def load_bank(path: Path | None = None) -> dict[str, dict]:
    """Priority and guidance by parameter ID from question_bank.json, if the file is there.

    Accepts a list of objects with "id", an object keyed by ID, or {"questions": [...]}. Only
    non-empty values are taken; nothing is filled in when a value is missing.
    """
    path = path or BANK_FILE
    if not path.exists():
        return {}
    stamp = path.stat().st_mtime
    if _bank_cache.get("stamp") == (path, stamp):
        return _bank_cache["data"]
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("questions"), list):
        data = data["questions"]
    items = data.items() if isinstance(data, dict) else ((d.get("id"), d) for d in data if isinstance(d, dict))
    out = {}
    for qid, d in items:
        if not qid or not isinstance(d, dict):
            continue
        row = {}
        for key, names in _BANK_KEYS.items():
            v = next((d[n] for n in names if isinstance(d.get(n), str) and d[n].strip()), None)
            if v:
                row[key] = v.strip()
        out[str(qid).strip()] = row
    _bank_cache.update(stamp=(path, stamp), data=out)
    return out


def with_guidance(questions: list[dict], bank: dict[str, dict] | None = None) -> list[dict]:
    """Copies of the questions with priority, meaning, evidence and step from the question bank."""
    bank = load_bank() if bank is None else bank
    return [{**q, **bank[q["id"]]} if q["id"] in bank else q for q in questions]


def priority(q: dict) -> str | None:
    """Priority from the question content; None means "Not set" (never guessed)."""
    p = q.get("priority")
    p = p.strip().capitalize() if isinstance(p, str) else None
    return p if p in PRIORITIES else None


def has_priorities(questions: list[dict]) -> bool:
    return any(priority(q) for q in questions)


# ---------- Engine ----------

def run(form: str, questions: list[dict], snap: dict, fixed=frozenset()) -> dict:
    """The engine on a submission's saved answers (snap: answers, profile, today)."""
    if form == "first":
        return scoring.evaluate_first(questions, snap["answers"], fixed)
    return scoring.evaluate(questions, MODULES, snap["answers"], snap["profile"], snap["today"],
                            proof=form == "detailed", fixed=fixed)


def pct(v: float) -> str:
    """A score as shown: one decimal, rounded down (89.96 -> 89.9%)."""
    return f"{scoring.round1(v):g}%"


def marks_needed(raw: float, target: float = TARGET) -> float:
    """Marks still needed to reach the target, rounded UP to one decimal (0 once reached)."""
    gap = target - raw
    return 0.0 if gap <= scoring.EPS else math.ceil(gap * 10 - scoring.EPS) / 10


def areas(form: str, result: dict) -> list[dict]:
    """Score by area: modules (Quick, Detailed) or Website / Social media (First look)."""
    if form != "first":
        return [{"id": m["id"], "name": m["name"], "met": m["met"], "applicable": m["applicable"],
                 "raw": m["raw"], "percent": m["percent"]} for m in result["modules"]]
    out = []
    for aid, name, ids in FIRST_AREAS:
        met = sum(1 for i in ids if result["results"][i]["status"] == "A")
        raw = met / len(ids) * 100
        out.append({"id": aid, "name": name, "met": met, "applicable": len(ids), "raw": raw,
                    "percent": scoring.round1(raw)})
    return out


def area_of(form: str, q: dict) -> str:
    if form != "first":
        return q["module"]
    return next(aid for aid, _, ids in FIRST_AREAS if q["id"] in ids)


def label(form: str, qid: str) -> str:
    """How a parameter is named in sentences: its ID, or "question 3" on First look."""
    if form == "first":
        return f"question {next(i for i, q in enumerate(FIRST_LOOK) if q['id'] == qid) + 1}"
    return qid


# ---------- Gaps, action types (B) ----------

def _kinds(r: dict) -> set[str]:
    return {p["kind"] for p in r.get("problems", [])}


def gap_reason(form: str, r: dict) -> str:
    """Why a parameter is a gap, as a REASONS key."""
    if form == "first":
        return "depends" if r.get("locked") else "no"
    if r.get("locked"):
        return "depends"
    if r["status"] == "D":
        return "draft"
    if r.get("proofFailed"):
        k = _kinds(r)
        if "expired" in k:
            return "expired"
        if k & {"missing", "invalid"}:
            return "missing"  # blank, future dates and badly formed PAN/TAN/GSTIN count as not entered
        return "figure" if "contradicts" in k else "late"
    return "na"


def action_of(r: dict) -> str | None:
    """Action type (ACTIONS key) for a parameter's own result; None when it is met.

    First match: Finish (Applied-Draft), Renew (expired), Fill in (marked Available but details
    missing or badly formed), Improve (a figure or date does not meet the parameter), Start.
    """
    if r["status"] in ("A", "X"):
        return None
    if r["status"] == "D":
        return "finish"
    if r.get("proofFailed"):
        k = _kinds(r)
        if "expired" in k:
            return "renew"
        if k & {"missing", "invalid"}:
            return "fill"
        return "improve"
    return "start"  # Not Available, or not answered


def main_of(q: dict) -> str | None:
    """The main parameter this one follows, if any."""
    return q.get("dependsOn")


def _mains(by_id: dict, qid: str) -> list[str]:
    out, m = [], main_of(by_id[qid])
    while m and m in by_id and m not in out:
        out.append(m)
        m = main_of(by_id[m])
    return out


# ---------- How to fix: a short, rule-based summary per gap ----------

# First look has no stored meaning or note, so these steps are written for its 10 questions.
FIRST_LOOK_STEPS = {
    "S01": ["Get a domain in the NGO's name and a simple website (a free or low-cost site builder is enough).",
            "Make sure the address opens on a phone and a computer, then enter it in the form."],
    "S02": ["Add something new at least once a month: a program update, an event, photos or a news item.",
            "Name one person who keeps the website up to date."],
    "S03": ["Add a page or footer with your registration number, 12A/12AB and 80G details."],
    "S04": ["Add a page that lists your Board members or trustees, with their roles."],
    "S05": ["Upload your latest annual report and audited accounts (PDF) and link to them from the main menu."],
    "S06": ["Write a short page for each program: what you do, for whom, and the results, with a few photos."],
    "S07": ["Add a Contact page with your registered address, a phone number and an official email ID (not a personal one)."],
    "S08": ["Open profiles on at least 3 platforms your supporters use (for example Facebook, Instagram, LinkedIn, YouTube or X).",
            "Use the NGO's name on each, then enter the links in the form."],
    "S09": ["Plan at least 2 posts a month for every platform you use: program stories, photos, thank-you notes."],
    "S10": ["Use the same name and logo as your website on every profile, and add your website link to each."],
}


def fix_summary(form: str, q: dict, own: dict, base_r: dict, stated: str | None, profile: dict,
                main_label: str | None = None) -> dict:
    """{"headline", "steps"}: what is wrong and how to fix it, in plain words.

    Built only from what the app already holds: the engine's reason (missing, expired, draft, a
    figure or date that fails), the parameter's own wording, meaning and note, and the key details
    it asks for. Nothing about the NGO is guessed.
    """
    steps: list[str] = []
    if form == "first":
        if base_r.get("locked"):
            return {"headline": f"Counts as No until {main_label} is Yes.",
                    "steps": [f"Fix {main_label} first."] + FIRST_LOOK_STEPS.get(q["id"], [])}
        return {"headline": "Not in place yet." if stated == "N" else "Not answered yet.",
                "steps": FIRST_LOOK_STEPS.get(q["id"], []) + ["Then change the answer to Yes and submit again."]}

    labels = [f["label"] for f in scoring.fields_for(q, profile)]
    msgs = [p["msg"] for p in own.get("problems", [])]
    action = action_of(own)
    meaning = (q.get("meaning") or "").strip()
    if base_r.get("locked"):
        headline = f"Counts only once {main_label} is met."
        steps.append(f"Fix {main_label} first; this one follows it.")
    elif stated is None:
        headline = "Not answered yet."
    else:
        headline = {"finish": "Already applied for or in draft.", "start": "Not in place yet.",
                    "renew": "The information has expired.", "fill": "Marked Available, but key details are missing or wrong.",
                    "improve": "A figure or date does not meet the parameter."}.get(action, "Not met.")
    if action == "finish":
        steps.append("Complete it: get the approval, filing or document finalised.")
    elif action == "renew":
        steps += [m + "." for m in msgs if m]
        steps.append("Renew it, then enter the new date and number in the form.")
    elif action == "fill":
        steps += [m + "." for m in msgs if m]
        steps.append("Enter the correct details in the form. The work may already be done.")
    elif action == "improve":
        steps += [m + "." for m in msgs if m]
        if any(p["kind"] == "late" for p in own.get("problems", [])):
            steps.append("Meet the time limit from now on. Whether a late date should score 0 is still being decided.")
        else:
            steps.append("Change the practice so the figures meet the parameter, then update the details.")
    elif meaning and not base_r.get("locked"):
        steps.append(f"What is needed: {meaning}")
    if labels and action in ("start", "finish"):
        steps.append("Keep ready as proof: " + ", ".join(labels) + ".")
    if stated != "A":  # not yet marked Available
        steps.append("Then mark it Available" + (" and enter these details" if form == "detailed" and labels else "")
                     + ", and submit again.")
    if q.get("note"):
        steps.append(f"Good to know: {q['note'].strip()}")
    return {"headline": headline, "steps": steps}


def fix_text(fix: dict) -> str:
    """The summary as one line, for the CSV and the report."""
    return " ".join([fix["headline"]] + fix["steps"])


def gaps(form: str, questions: list[dict], snap: dict, base: dict) -> list[dict]:
    """Every gap, in question order, with its area, priority, reason, action type and marks gained.

    gain = projected overall minus current overall when this gap alone is fixed (100 marks in total,
    so one mark is one percentage point). A dependent whose main parameter is open gains nothing
    alone. A dependent's action type is read from its own answer as if its main were fixed.
    """
    by_id = {q["id"]: q for q in questions}
    with_main: dict[frozenset, dict] = {}
    out = []
    for g in base["gaps"]:
        q, r = by_id[g["id"]], base["results"][g["id"]]
        alone = run(form, questions, snap, frozenset({g["id"]}))
        own = r
        if r.get("locked") and form != "first":
            chain = frozenset(_mains(by_id, g["id"]))
            if chain not in with_main:
                with_main[chain] = run(form, questions, snap, chain)
            own = with_main[chain]["results"][g["id"]]
        action = None if form == "first" else action_of(own)
        out.append({
            "id": g["id"], "text": q["text"], "area": area_of(form, q), "priority": priority(q),
            "reason": gap_reason(form, r), "action": action, "detail": r.get("reason", ""),
            "late": [p["msg"] for p in own.get("problems", []) if p["kind"] == "late"],
            "main": main_of(q), "gain": max(0.0, alone["raw"] - base["raw"]),
            "meaning": q.get("meaning") or "", "evidence": q.get("evidence") or "", "step": q.get("step") or "",
            "fix": fix_summary(form, q, own, r, (snap["answers"].get(g["id"]) or {}).get("status"),
                               snap.get("profile") or {}, label(form, main_of(q)) if main_of(q) else None),
        })
    return out


def blocked_by(gap: dict, gap_ids: set[str], fixed: set[str]) -> str | None:
    """The open main parameter that has to be ticked first, or None if this gap can be ticked."""
    m = gap["main"]
    return m if m and m in gap_ids and m not in fixed else None


def _prio_index(p: str | None) -> int:
    return PRIORITIES.index(p) if p else len(PRIORITIES)


def gap_order(g: dict) -> tuple:
    """Priority first, then marks gained (never marks first: they depend on module size)."""
    return (_prio_index(g["priority"]), -g["gain"], g["id"])


# ---------- Main issues (A) ----------

def issues(form: str, questions: list[dict], snap: dict, base: dict, gap_list: list[dict]) -> list[dict]:
    """Gaps grouped as main issues, sorted by priority then marks.

    An issue is a gap whose main parameter is not itself a gap; its dependent gaps sit inside it.
    It takes the highest priority found among its parameters. gain: marks from fixing the main
    parameter alone; gain_all: marks if its dependents are then met too.
    """
    by = {g["id"]: g for g in gap_list}
    groups: dict[str, list[str]] = {}
    for g in gap_list:
        root, seen = g["id"], set()
        while by[root]["main"] in by and root not in seen:
            seen.add(root)
            root = by[root]["main"]
        groups.setdefault(root, []).append(g["id"])
    out = []
    for root, ids in groups.items():
        m = by[root]
        deps = [i for i in ids if i != root]
        prios = [by[i]["priority"] for i in ids if by[i]["priority"]]
        gain_all = m["gain"]
        if deps:
            gain_all = max(0.0, run(form, questions, snap, frozenset(ids))["raw"] - base["raw"])
        out.append({
            "id": root, "text": m["text"], "area": m["area"], "main": m,
            "priority": min(prios, key=PRIORITIES.index) if prios else None,
            "action": m["action"], "reason": m["reason"], "deps": deps, "holds_back": len(deps),
            "gain": m["gain"], "gain_all": gain_all,
            "critical": [i for i in ids if by[i]["priority"] == "Critical"],
        })
    out.sort(key=issue_order)
    return out


def issue_order(i: dict) -> tuple:
    return (_prio_index(i["priority"]), -i["gain_all"], -i["gain"], i["id"])


def fix_overview(issue_list: list[dict]) -> list[dict]:
    """How many issues need each action type, in ACTIONS order: [{"action", "name", "hint", "count", "ids"}]."""
    out = []
    for key, (name, hint) in ACTIONS.items():
        ids = [i["id"] for i in issue_list if i["action"] == key]
        if ids:
            out.append({"action": key, "name": name, "hint": hint, "count": len(ids), "ids": ids})
    return out


# ---------- Projection and route to 90% ----------

def project(form: str, questions: list[dict], snap: dict, gap_list: list[dict], fixed: set[str]) -> tuple[dict, set[str], set[str]]:
    """Projected result for the ticked gaps. Returns (result, kept, dropped).

    A tick is dropped when it cannot count: its main parameter is not ticked (unticking a main
    unticks its dependents), or the fixes make it not applicable (C30 once C29 is fixed). The
    engine then runs again on what is left, until nothing changes.
    """
    gap_ids = {g["id"] for g in gap_list}
    by_id = {g["id"]: g for g in gap_list}
    kept = {i for i in fixed if i in gap_ids}
    while True:
        kept = {i for i in kept if not blocked_by(by_id[i], gap_ids, kept)}
        result = run(form, questions, snap, frozenset(kept))
        still = {i for i in kept if result["results"][i]["status"] == "A"}
        if still == kept:
            return result, kept, set(fixed) - kept
        kept = still


def route_to_target(form: str, questions: list[dict], snap: dict, gap_list: list[dict], fixed: set[str],
                    target: float = TARGET) -> set[str]:
    """Tick gaps by priority, then marks gained, until the projection reaches the target (or none are left)."""
    gap_ids = {g["id"] for g in gap_list}
    result, chosen, _ = project(form, questions, snap, gap_list, set(fixed))
    while result["raw"] + scoring.EPS < target:
        options = [g for g in gap_list if g["id"] not in chosen and not blocked_by(g, gap_ids, chosen)]
        if not options:
            break
        before = len(chosen)
        for g in sorted(options, key=gap_order):
            result, kept, _ = project(form, questions, snap, gap_list, chosen | {g["id"]})
            if len(kept) > before:  # this one counts (it did not become not applicable)
                chosen = kept
                break
        else:
            break
    return chosen


# ---------- Critical check (C), backed by details (D), coverage (G), strengths ----------

def critical_check(gap_list: list[dict], questions: list[dict]) -> dict:
    """Open Critical gaps. known is False when no parameter has a priority yet."""
    return {"known": has_priorities(questions), "open": [g["id"] for g in gap_list if g["priority"] == "Critical"]}


def critical_text(check: dict, raw: float) -> str:
    if not check["known"]:
        return "Critical check not available: priorities are not set for these parameters yet."
    n = len(check["open"])
    if not n:
        return "No Critical items are open."
    items = "1 Critical item is open" if n == 1 else f"{n} Critical items are open"
    return f"{pct(raw)}, but {items}." if raw + scoring.EPS >= TARGET else f"{items[0].upper()}{items[1:]}."


def backed_by_details(form: str, questions: list[dict], snap: dict, base: dict) -> dict | None:
    """Detailed only. Of the parameters marked Available that ask for key information, how many have
    complete, valid, unexpired details. A figure or date that fails the parameter still counts as
    backed (the details are there). Self-reported; not verification."""
    if form != "detailed":
        return None
    claimed = backed = 0
    for q in questions:
        r = base["results"][q["id"]]
        stated = (snap["answers"].get(q["id"]) or {}).get("status")
        if stated != "A" or r.get("locked") or r["status"] == "X" or not scoring.fields_for(q, snap["profile"]):
            continue
        claimed += 1
        if not _kinds(r) & {"missing", "invalid", "expired"}:
            backed += 1
    if not claimed:
        return None
    return {"backed": backed, "claimed": claimed, "percent": backed / claimed * 100}


def coverage(form: str, questions: list[dict], base: dict) -> dict:
    na = sum(1 for q in questions if base["results"][q["id"]]["status"] == "X")
    return {"applicable": len(questions) - na, "na": na}


def coverage_text(form: str, cov: dict) -> str:
    noun = "question" if form == "first" else "applicable parameter"
    n = cov["applicable"]
    out = f"Scored on {n} {noun}{'s' if n != 1 else ''}"
    if cov["na"]:
        out += f"; {cov['na']} {'is' if cov['na'] == 1 else 'are'} not applicable"
    return out + "."


def strengths(form: str, questions: list[dict], base: dict, area: str | None = None, limit: int | None = 5) -> list[dict]:
    """Met parameters, highest priority first, then the ones worth most marks, then question order."""
    weight = {}
    if form == "first":
        weight = {q["id"]: 10.0 for q in questions}
    else:
        apps = {m["id"]: m["applicable"] for m in base["modules"]}
        weight = {q["id"]: scoring.MODULE_MARKS / apps[q["module"]] if apps.get(q["module"]) else 0 for q in questions}
    met = [(i, q) for i, q in enumerate(questions)
           if base["results"][q["id"]]["status"] == "A" and (area is None or area_of(form, q) == area)]
    met.sort(key=lambda t: (_prio_index(priority(t[1])), -weight[t[1]["id"]], t[0]))
    out = [{"id": q["id"], "text": q["text"], "area": area_of(form, q), "priority": priority(q)} for _, q in met]
    return out if limit is None else out[:limit]


# ---------- Readiness by purpose (E) ----------

_YES = {"yes", "y", "true", "1", "approved", "x"}


def load_readiness(path: Path | None = None) -> list[dict]:
    """Rows of readiness_map.csv (parameter_id, purpose, reason, approved). Missing file: no rows."""
    path = path or READINESS_FILE
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = []
        for r in csv.DictReader(fh):
            r = {(k or "").strip().lower().replace(" ", "_"): (v or "").strip() for k, v in r.items()}
            qid, purpose = r.get("parameter_id", ""), r.get("purpose", "")
            if qid and purpose:
                rows.append({"id": qid.upper(), "purpose": purpose, "reason": r.get("reason", ""),
                             "approved": r.get("approved", "").lower() in _YES})
        return rows


def readiness(form: str, questions: list[dict], base: dict, profile: dict, rows: list[dict] | None = None) -> list[dict]:
    """Per purpose: "X of Y in place" and open Critical items, from approved rows only.

    Not on First look. A purpose is left out until it has approved rows that apply to this form,
    and foreign funding is left out when the profile says there is no foreign contribution.
    """
    if form == "first":
        return []
    rows = load_readiness() if rows is None else rows
    prio = {q["id"]: priority(q) for q in questions}
    res = base["results"]
    order = PURPOSES + [p for p in dict.fromkeys(r["purpose"] for r in rows) if p not in PURPOSES]
    out = []
    for purpose in order:
        if purpose == "Foreign funding" and profile.get("fc") == "No":
            continue
        picked = list(dict.fromkeys(r["id"] for r in rows if r["approved"] and r["purpose"] == purpose and r["id"] in res))
        app = [i for i in picked if res[i]["status"] != "X"]
        if not app:
            continue
        open_ = [i for i in app if res[i]["status"] != "A"]
        reasons = {r["id"]: r["reason"] for r in rows if r["approved"] and r["purpose"] == purpose}
        out.append({"purpose": purpose, "in_place": len(app) - len(open_), "total": len(app), "open": open_,
                    "critical": [i for i in open_ if prio.get(i) == "Critical"], "reasons": reasons})
    return out


# ---------- Written finding (F) ----------

_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def _num_word(n: int) -> str:
    return _WORDS[n] if 0 <= n < len(_WORDS) else str(n)


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def finding(form: str, base: dict, area_list: list[dict], issue_list: list[dict], route_count: int | None,
            questions: list[dict]) -> list[str]:
    """Three or four plain sentences built by fixed rules (no AI service).

    Covers the overall position, strongest and weakest areas, the most important issue and what
    reaching 90% would take. route_count: items in the suggested route to 90% (None if it cannot
    reach 90%). Handles ties, all areas equal, no gaps and nothing met.
    """
    noun = "item" if form == "first" else "parameter"
    scored = [a for a in area_list if a["raw"] is not None]
    met = sum(a["met"] for a in scored)
    app = sum(a["applicable"] for a in scored)
    raw = base["raw"]
    out = []

    # 1. Overall position
    if app and met == app:
        out.append(f"You meet all {app} {noun}s, a score of 100%.")
    elif met == 0:
        out.append(f"You do not meet any of the {app} {noun}s yet, so your score is 0%.")
    else:
        out.append(f"You meet {met} of {app} {noun}s, a score of {pct(raw)} ({BAND_RANGE[scoring.band(raw)].lower()}).")

    # 2. Strongest and weakest area
    if len(scored) > 1:
        hi = max(a["raw"] for a in scored)
        lo = min(a["raw"] for a in scored)
        if hi - lo <= scoring.EPS:
            if met == app:
                out.append("Every area is fully met.")
            elif met == 0:
                out.append("No area has anything in place yet.")
            else:
                out.append(f"All your areas score the same, {pct(hi)}.")
        else:
            first = form == "first"
            strong = [a["name"].lower() if first else a["name"] for a in scored if hi - a["raw"] <= scoring.EPS]
            weak = [a["name"].lower() if first else a["name"] for a in scored if a["raw"] - lo <= scoring.EPS]
            best = "stronger" if len(scored) == 2 else "strongest"
            if first:  # "Your website is your stronger area, and social media needs the most work."
                out.append(f"Your {_join(strong)} is your {best} area, and {_join(weak)} needs the most work.")
            else:
                s = (f"{strong[0]} is your {best} area" if len(strong) == 1
                     else f"{_join(strong)} are your {best} areas")
                w = f"{weak[0]} needs" if len(weak) == 1 else f"{_join(weak)} need"
                out.append(f"{s} ({pct(hi)}), and {w} the most work ({pct(lo)}).")

    # 3. The most important issue
    if issue_list:
        top = issue_list[0]
        lead = ("The most important issue is" if has_priorities(questions)
                else "With no priorities set yet, the issue worth the most marks is")
        held = (f", which holds back {_plural(top['holds_back'], 'other item')}" if top["holds_back"] else "")
        out.append(f"{lead} {label(form, top['id'])}, “{top['text'].rstrip('.?')}”{held}.")

    # 4. What reaching 90% would take
    n_gaps = sum(1 + len(i["deps"]) for i in issue_list)
    if not n_gaps:
        out.append("There is nothing left to fix: keep your details up to date and submit again when anything changes.")
    elif raw + scoring.EPS >= TARGET:
        out.append(f"You are at 90% or above, with {_plural(n_gaps, noun)} still open.")
    elif route_count:
        word = _num_word(route_count)
        out.append(f"{word[0].upper()}{word[1:]} more {noun}{'' if route_count == 1 else 's'} would take you to 90%.")
    else:
        out.append("Even fixing every open item would not reach 90%.")
    return out


# ---------- Progress: what changed since the last submission ----------

def changes(prev: dict, cur: dict) -> dict[str, list[str]]:
    """Compare two results of the same form: newly met, newly missed, still open (question order)."""
    gap = ("N", "D")
    pr, cr = prev["results"], cur["results"]
    ids = [i for i in cr if i in pr]
    return {
        "newly_met": [i for i in ids if cr[i]["status"] == "A" and pr[i]["status"] != "A"],
        "newly_missed": [i for i in ids if cr[i]["status"] in gap and pr[i]["status"] == "A"],
        "still_open": [i for i in ids if cr[i]["status"] in gap and pr[i]["status"] in gap],
    }


# ---------- 1-year plan ----------

def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def quarters(start: date) -> list[tuple[date, date]]:
    """Four quarters counted from the submission date (not the financial year)."""
    return [(_add_months(start, 3 * k), _add_months(start, 3 * (k + 1)) - timedelta(days=1)) for k in range(4)]


def default_quarter(g: dict) -> int:
    """1-4 from priority; 0 means Unplanned (no priority set)."""
    return PRIORITY_QUARTER.get(g["priority"] or "", 0)


def plan_projection(form: str, questions: list[dict], snap: dict, gap_list: list[dict],
                    quarter_of: dict[str, int]) -> list[float]:
    """Projected unrounded score at the end of Q1..Q4 if each planned gap is fixed in its quarter."""
    out = []
    for k in range(1, 5):
        planned = {i for i, qn in quarter_of.items() if 1 <= qn <= k}
        out.append(project(form, questions, snap, gap_list, planned)[0]["raw"])
    return out


def plan_sentence(now: float, curve: list[float], qtrs: list[tuple[date, date]]) -> str:
    if now + scoring.EPS >= TARGET:
        return "You are already at 90% or above. The plan keeps closing the remaining gaps."
    reach = next((k for k, v in enumerate(curve) if v + scoring.EPS >= TARGET), None)
    if reach is not None:
        return f"With this plan you reach 90% by the end of Q{reach + 1} ({qtrs[reach][1]:%d %b %Y})."
    return f"This plan does not reach 90%. It ends at {pct(curve[-1])}. Plan more items, or move some into earlier quarters."


# ---------- CSV ----------

def csv_safe(v):
    """Stop spreadsheets from running a cell as a formula (=, +, -, @, tab, carriage return)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def csv_rows(form: str, issue_list: list[dict], gap_list: list[dict], area_names: dict[str, str],
             plan: dict[str, dict] | None = None, quarter_label: dict[int, str] | None = None) -> list[dict]:
    """One row per gap, grouped by issue in issue order, every cell made safe for spreadsheets."""
    by = {g["id"]: g for g in gap_list}
    rows = []
    for iss in issue_list:
        for gid in [iss["id"]] + iss["deps"]:
            g = by[gid]
            p = (plan or {}).get(gid) if form != "first" else None
            row = {
                "Issue": iss["id"], "Parameter": gid, "Area": area_names[g["area"]], "Text": g["text"],
                "Priority": g["priority"] or "Not set",
                "Action type": ACTIONS[g["action"]][0] if g["action"] else "",
                "Reason": REASONS[g["reason"]], "Details": g["detail"], "How to fix": fix_text(g["fix"]),
                "Marks gained if fixed alone": round(g["gain"], 2),
            }
            if form != "first":
                q = p["quarter"] if p else default_quarter(g)
                row.update({"Planned quarter": (quarter_label or {}).get(q, ""),
                            "Owner": p["owner"] if p else "",
                            "Progress": PROGRESS[p["progress"]] if p else PROGRESS["not_started"]})
            rows.append({k: csv_safe(v) for k, v in row.items()})
    return rows


# ---------- One-file HTML report for A4 printing ----------

def report_html(ctx: dict) -> str:
    """A self-contained HTML report (no scripts, no outside files). Every value is escaped here.

    ctx: org, form_name, submitted (date), score (raw), band, finding (sentences), coverage,
    critical, backed (text or ""), areas (list of area dicts), issues (top issues), plan (rows of
    quarter, id, text, owner, progress) or None, invite (text or "").
    """
    e = escape
    band = ctx["band"]
    fill = {"high": "#C6EFCE", "mid": "#FFEB9C", "low": "#FFC7CE"}[band]
    area_rows = ""
    for a in ctx["areas"]:
        score, count = ("Not applicable", "") if a["raw"] is None else (pct(a["raw"]), f"{a['met']} / {a['applicable']}")
        area_rows += f"<tr><td>{e(a['name'])}</td><td>{e(score)}</td><td>{e(count)}</td></tr>"
    issue_rows = "".join(
        f"<tr><td>{e(i['label'])}</td><td>{e(i['text'])}"
        f"{'<div class=fx>' + e(i['fix']) + '</div>' if i.get('fix') else ''}</td><td>{e(i['priority'] or 'Not set')}</td>"
        f"<td>{e(i['action'])}</td><td>{e(str(i['holds_back']) if i['holds_back'] else '')}</td></tr>"
        for i in ctx["issues"])
    plan = ""
    if ctx.get("plan"):
        plan_rows = "".join(f"<tr><td>{e(r['quarter'])}</td><td>{e(r['id'])}</td><td>{e(r['text'])}</td>"
                            f"<td>{e(r['owner'])}</td><td>{e(r['progress'])}</td></tr>" for r in ctx["plan"])
        plan = ("<h2>1-year plan</h2><table><tr><th>Quarter</th><th>ID</th><th>Parameter</th><th>Owner</th>"
                f"<th>Progress</th></tr>{plan_rows}</table>")
    issues_block = ("<p>No issues are open.</p>" if not ctx["issues"] else
                    "<table><tr><th>ID</th><th>Issue</th><th>Priority</th><th>Action</th><th>Holds back</th></tr>"
                    f"{issue_rows}</table>")
    invite = f'<div class="invite">{e(ctx["invite"])}</div>' if ctx.get("invite") else ""
    backed = f"<li>{e(ctx['backed'])}</li>" if ctx.get("backed") else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Credibility Assessment · {e(ctx['org'])}</title>
<style>
@page {{ size: A4; margin: 14mm; }}
body {{ font: 10.5pt Arial, Helvetica, sans-serif; color: #1c1a3a; max-width: 182mm; margin: 0 auto; }}
h1 {{ font-size: 17pt; margin: 0 0 2px; color: #211585; }}
h2 {{ font-size: 12pt; margin: 16px 0 6px; color: #452fa3; break-after: avoid; }}
.m {{ color: #5d5a77; }}
.score {{ display: flex; gap: 14px; align-items: center; margin-top: 10px; }}
.score b {{ font-size: 26pt; }}
.band {{ background: {fill}; border-radius: 99px; padding: 3px 10px; font-weight: 600; }}
.finding p {{ margin: 4px 0; line-height: 1.45; }}
ul {{ margin: 6px 0; padding-left: 18px; }}
table {{ width: 100%; border-collapse: collapse; }}
tr {{ break-inside: avoid; }}
td, th {{ text-align: left; padding: 4px 6px; border-bottom: 1px solid #ddd; vertical-align: top; }}
th {{ font-size: 9pt; color: #5d5a77; }}
.invite {{ margin-top: 16px; padding: 10px 12px; border: 1px solid #d6cff2; border-radius: 8px; background: #f7f6fb; }}
.fx {{ margin-top: 3px; font-size: 9pt; color: #3d3a58; }}
.foot {{ margin-top: 18px; font-size: 9pt; color: #5d5a77; }}
</style></head><body>
<h1>Credibility Assessment · {e(ctx['form_name'])}</h1>
<div class="m">{e(ctx['org'])} · submitted {ctx['submitted']:%d %b %Y} · Asteya Services</div>
<div class="score"><b>{e(pct(ctx['score']))}</b><span class="band">{e(BAND_RANGE[band])}</span></div>
<h2>Finding</h2><div class="finding">{''.join(f'<p>{e(s)}</p>' for s in ctx['finding'])}</div>
<ul><li>{e(ctx['coverage'])}</li><li>{e(ctx['critical'])}</li>{backed}</ul>
<h2>Score by area</h2><table><tr><th>Area</th><th>Score</th><th>Met / applicable</th></tr>{area_rows}</table>
<h2>Top issues</h2>{issues_block}
{plan}{invite}
<p class="foot">This result is based only on what was entered. No document has been checked.</p>
</body></html>"""
