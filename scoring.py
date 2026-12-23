"""Scoring rules: a Python port of the v1.8 preview's JavaScript engine (Engine.evaluate), plus the review
fixes. The v1.8 question bank no longer uses the older "int", "allowed", "gap" and "naGroup" rules, so
those code paths stay but do nothing; time limits now come from each parameter's "time" (timing()).
Scores are rounded down to one decimal (agreed earlier), not half-up as in the preview.

Answers use this shape, per question id:
    {"status": "A"|"N"|"D"|"X"|None, "naReason": str, "link": str, "info": {field_key: str}}
Statuses: A Available, N Not Available, D Applied/Draft, X NA.
"""

from __future__ import annotations

import math
import re
from datetime import date, timedelta

MODULE_MARKS = 12.5
STATUSES = ("A", "N", "D", "X")
DATE_TYPES = ("d", "e", "eo", "f")
NUM_TYPES = ("n", "p", "tot", "ben")
MULTI_SEP = "; "  # a multi-select field ("multi": True) is saved as its choices joined by this
PATTERNS = {
    "pan": (r"[A-Z]{5}[0-9]{4}[A-Z]", "PAN has 10 characters, like AAATA1234A"),
    "tan": (r"[A-Z]{4}[0-9]{5}[A-Z]", "TAN has 10 characters, like ABCD12345E"),
    "gst": (r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]{3}", "GSTIN has 15 characters"),
    "em": (r"[^\s@]+@[^\s@]+\.[^\s@]+", "Enter a full email ID"),
    "u": (r"(?i)(https?://)?[^\s/]+\.\S{2,}", "Enter a full web address"),
    "y": (r"\d{4}-\d{2}", "Write the year like 2025-26"),
    "yr": (r"(19|20)\d{2}", "Write the year like 2026"),
}
OPS = {"<": "below ", ">": "above ", "<=": "not more than ", ">=": "at least "}


def _text(v) -> str:
    return "" if v is None else str(v).strip()


def _num(v) -> float | None:
    try:
        n = float(_text(v))
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def _date(v) -> date | None:
    v = _text(v)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) or v < "1850-01-01":
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def fmt_in(n: float) -> str:
    """Format a number the Indian way: 1,00,000."""
    if n != int(n):
        return f"{n:g}"
    s = str(int(abs(n)))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    out = (head + "," + tail) if head else tail
    return ("-" if n < 0 else "") + out


def _workdays(a: date, b: date) -> int:
    """Monday-Friday days after a, up to and including b (public holidays not counted out)."""
    sign, (lo, hi) = (1, (a, b)) if b >= a else (-1, (b, a))
    days = sum(1 for i in range(1, (hi - lo).days + 1) if (lo + timedelta(days=i)).weekday() < 5)
    return sign * days


def check_field(f: dict, raw, today: str) -> dict | None:
    """None when the field is fine, otherwise {"kind", "msg"}."""
    v = _text(raw)
    label, t = f["label"], f["type"]
    if not v:
        return {"kind": "missing", "msg": f"{label} is not entered"}
    if t == "eo" and v == "none":
        return None
    if t in DATE_TYPES:
        if _date(v) is None:
            return {"kind": "invalid", "msg": f"{label} is not a valid date"}
        if t == "d" and v > today:
            return {"kind": "invalid", "msg": f"{label} is in the future"}
        if t in ("e", "eo") and v < today:
            return {"kind": "expired", "msg": f"{label} has passed"}
    elif t in NUM_TYPES:
        n = _num(v)
        if n is None or n < 0:
            return {"kind": "invalid", "msg": f"{label} must be a number"}
        if f.get("int") and n != int(n):
            return {"kind": "invalid", "msg": f"{label} must be a whole number"}
        if t == "p" and n > 100:  # fix: the cap now applies even when the field has a limit
            return {"kind": "invalid", "msg": f"{label} cannot be above 100"}
    elif t == "s":
        chosen = v.split(MULTI_SEP) if f.get("multi") else [v]
        if any(c not in f["options"] for c in chosen):
            return {"kind": "invalid", "msg": f"Choose {label}"}
    elif t in PATTERNS:
        pattern, msg = PATTERNS[t]
        value = v.upper() if t in ("pan", "tan", "gst") else v
        if not re.fullmatch(pattern, value):
            return {"kind": "invalid", "msg": msg}
        if t == "y" and (int(v[:4]) + 1) % 100 != int(v[5:]):
            return {"kind": "invalid", "msg": PATTERNS["y"][1]}
    return None


def fields_for(q: dict, profile: dict) -> list[dict]:
    return [f for f in q.get("fields", []) if not f.get("onlyFor") or profile.get("legal") == f["onlyFor"]]


def contradictions(q: dict, info: dict, profile: dict) -> list[tuple[str, str]]:
    """Figures that contradict the parameter's own wording, as (kind, message). These score 0.

    kind is "contradicts" for a figure, or "late" for a time limit between two dates. Late dates
    still score 0 here (unchanged); results.py shows them as a note because that rule is still open.
    """
    out: list[tuple[str, str]] = []
    by_key = {f["key"]: f for f in q.get("fields", [])}
    for f in fields_for(q, profile):
        n = _num(info.get(f["key"])) if _text(info.get(f["key"])) else None
        if n is not None:
            if f.get("limit"):
                op, lim = f["limit"]
                ok = {"<": n < lim, ">": n > lim, "<=": n <= lim, ">=": n >= lim}[op]
                if not ok:
                    out.append(("contradicts", f"{f['label']} is {fmt_in(n)}, but this parameter needs {OPS[op]}{fmt_in(lim)}"))
            if f.get("allowed") and n not in f["allowed"]:
                need = " or ".join(fmt_in(a) for a in f["allowed"])
                out.append(("contradicts", f"{f['label']} is {fmt_in(n)}, but this parameter needs {need}"))
            if f.get("atLeast"):  # compared with the total entered in another field
                k, part = f["atLeast"]
                total = _num(info.get(k)) if _text(info.get(k)) else None
                other = by_key[k]["label"]
                if total is not None:
                    if n * part < total:
                        need = f"all {fmt_in(total)}" if part == 1 else f"at least one third of {fmt_in(total)}"
                        out.append(("contradicts", f"{f['label']} is {fmt_in(n)}, but this parameter needs {need} ({other})"))
                    elif n > total:  # fix: a part cannot exceed its total
                        out.append(("contradicts", f"{f['label']} is {fmt_in(n)}, which is more than {other} ({fmt_in(total)})"))
        gap = f.get("gap")
        if gap:  # fix: time limits between two dates
            this_d, from_d = _date(info.get(f["key"])), _date(info.get(gap["from"]))
            if this_d and from_d:
                work = gap.get("unit") == "workdays"
                diff = _workdays(from_d, this_d) if work else (this_d - from_d).days
                unit = "working days" if work else "days"
                other = by_key[gap["from"]]["label"]
                lo, hi = gap.get("min", 0), gap.get("max")
                if diff < 0 <= lo:
                    out.append(("late", f"{f['label']} is before {other}"))
                elif diff < lo:
                    out.append(("late", f"{f['label']} is {diff} {unit} after {other}, but this parameter needs at least {lo} {unit}"))
                elif hi is not None and diff > hi:
                    out.append(("late", f"{f['label']} is {diff} {unit} after {other}, but this parameter needs {hi} {unit} or less"))
    return out


# ---- Key details saved before v1.8. Five parameters gained a year field (or a choice) in v1.8, which moved
# their other fields to new keys. probe: an old-only sign (a date where v1.8 keeps a year or a choice);
# moves: old key -> new key; anything else the probe stood for is dropped (C52's appointment date has
# no v1.8 equivalent). Applying it twice changes nothing, because the probe is no longer a date.
V18_FIELD_MOVES = {
    "C06": ("k2", {"k2": "k3"}),
    "C28": ("k2", {"k2": "k3"}),
    "C27": ("k1", {"k1": "k2", "k2": "k3"}),
    "C43": ("k1", {"k1": "k2", "k2": "k3"}),
    "C52": ("k2", {"k3": "k4"}),
}
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def upgrade_info(qid: str, info: dict) -> dict:
    """Key details of one parameter in the v1.8 layout (a new dict only when something moved)."""
    rule = V18_FIELD_MOVES.get(qid)
    if not rule or not info:
        return info
    probe, moves = rule
    if not _ISO_DAY.fullmatch(_text(info.get(probe))) or any(_text(info.get(k)) for k in set(moves.values()) - set(moves)):
        return info
    out = {k: v for k, v in info.items() if k not in moves and k != probe}
    for old, new in moves.items():
        if _text(info.get(old)):
            out[new] = info[old]
    return out


def upgrade_answers(answers: dict) -> dict:
    """All answers in the v1.8 layout; the given dict is never changed."""
    if not any(qid in V18_FIELD_MOVES for qid in answers):
        return answers
    return {qid: ({**a, "info": upgrade_info(qid, a.get("info") or {})} if qid in V18_FIELD_MOVES else a)
            for qid, a in answers.items()}


# ---- Time limits stated in the parameter's own wording (v1.8 "time"). Late scores 0.
# Government extensions are not counted. Dates are ISO strings, so they compare as text.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def show(d: str) -> str:
    """2026-10-05 -> 5 Oct 2026."""
    return f"{int(d[8:])} {MONTHS[int(d[5:7]) - 1]} {d[:4]}"


def add_days(d: str, n: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def add_workdays(d: str, n: int) -> str:
    """n Monday-Friday days after d (public holidays are not counted out)."""
    day = date.fromisoformat(d)
    while n > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day.isoformat()


def add_month(d: str) -> str:
    """One calendar month later; 31 Jan becomes the last day of February."""
    y, m, day = (int(x) for x in d.split("-"))
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(day, last)).isoformat()


def _next_year(y: str) -> str:
    """2025 -> 2026; 2025-26 -> 2026-27."""
    if len(y) == 4:
        return str(int(y) + 1)
    return f"{int(y[:4]) + 1}-{(int(y[:4]) + 2) % 100:02d}"


def due_date(q: dict, year: str) -> str:
    return f"{int(year[:4]) + q['time']['after']}-{q['time']['md']}"


def latest_due(q: dict, today: str) -> str:
    """The latest year whose due date has passed."""
    year_field = next(f for f in q["fields"] if f["key"] == q["time"]["year"])
    y = "2015" if year_field["type"] == "yr" else "2015-16"
    while due_date(q, _next_year(y)) < today:
        y = _next_year(y)
    return y


def timing(q: dict, info: dict, today: str) -> dict | None:
    """A problem ({"kind", "msg"}) when the parameter's own time limit is not met, else None.
    Fields that are missing or not valid are reported by check_field instead, so they are skipped here."""
    t = q.get("time")
    if not t:
        return None
    by_key = {f["key"]: f for f in q["fields"]}

    def label(k: str) -> str:
        return by_key[k]["label"]

    def good(k: str) -> bool:
        return check_field(by_key[k], info.get(k), today) is None

    def late(msg: str) -> dict:
        extension = q.get("module") == "C" and t.get("md") != "10-30"
        return {"kind": "late", "msg": msg + (" (government extensions are not counted)" if extension else "")}

    def wrong(msg: str) -> dict:
        return {"kind": "invalid", "msg": msg}

    if t["kind"] == "due":
        if not good(t["year"]):
            return None
        y, need = _text(info.get(t["year"])), latest_due(q, today)
        if y < need:
            return late(f"{label(t['year'])} is {y}, but {need} was due by {show(due_date(q, need))}")
        if not good(t["date"]):
            return None
        d, end, by = _text(info.get(t["date"])), f"{int(y[:4]) + 1}-03-31", due_date(q, y)
        if t["after"] and len(y) > 4 and d <= end:
            return wrong(f"{label(t['date'])} is before the end of {y}")
        return late(f"{label(t['date'])} is {show(d)}, after the due date {show(by)}") if d > by else None

    if not good(t["from"]) or not good(t["to"]) or (t.get("option") and not good(t["option"])):
        return None
    a, b = _text(info.get(t["from"])), _text(info.get(t["to"]))
    if b < a:
        return wrong(f"{label(t['to'])} is before {label(t['from']).lower()}")
    if t["kind"] == "notice":
        if add_days(a, t["days"]) > b:
            return late(f"Notice was sent on {show(a)}, less than {t['days']} days before the meeting on {show(b)}")
        return None
    days = (t.get("optionDays") or {}).get(_text(info.get(t["option"]))) if t.get("option") else None
    days = days or t.get("days")
    by = add_month(a) if t["kind"] == "month" else add_workdays(a, days) if t["kind"] == "workdays" else add_days(a, days)
    return late(f"{label(t['to'])} is {show(b)}, after the due date {show(by)}") if b > by else None


def beneficiary_share(q: dict, info: dict) -> dict | None:
    fields = q.get("fields", [])
    t = next((f for f in fields if f["type"] == "tot"), None)
    b = next((f for f in fields if f["type"] == "ben"), None)
    if not t or not b:
        return None
    tv, bv = _num(info.get(t["key"])), _num(info.get(b["key"]))
    if tv is None or bv is None or tv <= 0 or bv < 0:
        return None
    return {"share": bv / tv * 100, "over": bv > tv}


def auto_na(rule: dict | None, profile: dict) -> bool:
    if not rule:
        return False
    v = profile.get(rule["field"])
    if v is None or v == "":
        return False
    if "is" in rule:
        return v == rule["is"]
    if "not" in rule:
        return v != rule["not"]
    n = _num(v)
    return n is not None and n < rule["below"]


EPS = 1e-9  # absorbs float noise such as 89.99999999999999 for an exact 90


def round1(n: float) -> float:
    """One decimal, rounded DOWN: 89.96 shows as 89.9, so a score under 90 never reads 90.0."""
    return math.floor(n * 10 + EPS) / 10


def band(p: float) -> str:
    """Band from the unrounded score (round1 never crosses 75 or 90, so either value gives the same band)."""
    return "high" if p + EPS >= 90 else "mid" if p + EPS >= 75 else "low"


def evaluate(questions: list[dict], modules: list[dict], answers: dict, profile: dict, today: str, proof: bool,
             fixed: frozenset[str] | set[str] = frozenset()) -> dict:
    """Score the Quick or Detailed diagnostic. proof=True for the Detailed one (checks key details).

    fixed: parameter IDs to treat as Available with correct key information, for "What if we fix this?"
    projections. The answers themselves are never changed. Profile NA, main-parameter and
    "only if another is not met" rules still apply, so the whole result is recalculated.
    """
    by_id = {q["id"]: q for q in questions}
    res: dict[str, dict] = {}

    def visit(qid: str) -> dict:
        if qid in res:
            return res[qid]
        q, a = by_id[qid], answers.get(qid) or {}
        info = a.get("info") or {}
        r = res[qid] = {"status": None, "reason": "", "locked": False, "problems": []}

        def lock(s: str, why: str) -> dict:
            r.update(status=s, reason=why, locked=True)
            return r

        if auto_na(q.get("autoNA"), profile):
            return lock("X", "Not applicable, based on your organisation details")
        dep = q.get("dependsOn")
        if dep and dep in by_id:
            m = visit(dep)
            if m["status"] == "X":
                return lock("X", f"Not applicable, because {dep} is not applicable")
            if m["status"] in ("N", "D"):
                return lock("N", f"Counted as Not Available, because {dep} is not met")
        # Applies only when the other parameter is not met: answered so, or contradicted by its own figure.
        other = q.get("onlyIfNotMet")
        if other and other in by_id:
            o = visit(other)
            given = "A" if other in fixed else (answers.get(other) or {}).get("status")
            if o["status"] == "X" or (given == "A" and not o.get("contradicts")):
                return lock("X", f"Not applicable, because {other} is met")
        if qid in fixed:
            r.update(status="A", fixed=True)
            return r
        status = a.get("status")
        if status not in STATUSES:
            return r
        if status == "X":
            if not q.get("naAllowed"):
                return r
            r["status"], r["reason"] = "X", _text(a.get("naReason"))
            if not r["reason"]:
                r["needsReason"] = True
            return r
        r["status"] = status
        if status == "D":
            r["reason"] = "Applied or in draft"
        elif status == "N":
            r["reason"] = "Not Available"
        elif proof:
            problems = [p for f in fields_for(q, profile) if (p := check_field(f, info.get(f["key"]), today))]
            s = beneficiary_share(q, info)
            if s and s["over"]:
                problems.append({"kind": "invalid", "msg": "Expenses on beneficiaries cannot be more than total expenses"})
            late = timing(q, info, today)
            if late:
                problems.append(late)
            c = contradictions(q, info, profile)
            r["contradicts"] = bool(c)
            problems += [{"kind": k, "msg": m} for k, m in c]
            r["problems"] = problems
            if problems:
                r.update(status="N", proofFailed=True, reason=". ".join(p["msg"] for p in problems))
        return r

    for q in questions:
        visit(q["id"])

    # fix: alternatives such as F02/F03 cannot all be marked NA by the user
    groups: dict[str, list[str]] = {}
    for q in questions:
        if q.get("naGroup"):
            groups.setdefault(q["naGroup"], []).append(q["id"])
    for ids in groups.values():
        if len(ids) > 1 and all(res[i]["status"] == "X" and not res[i]["locked"] for i in ids):
            for i in ids:
                res[i]["conflict"] = f"{' and '.join(ids)} cannot all be NA. One of them applies to you."

    mods = []
    for m in modules:
        qs = [q for q in questions if q.get("module") == m["id"]]
        if not qs:
            continue
        app = [q for q in qs if res[q["id"]]["status"] != "X"]
        met = sum(1 for q in app if res[q["id"]]["status"] == "A")
        mods.append({
            "id": m["id"], "name": m["name"], "applicable": len(app), "met": met,
            "pending": sum(1 for q in app if not res[q["id"]]["status"]),
            "percent": round1(met / len(app) * 100) if app else None,
            "raw": met / len(app) * 100 if app else None,
            "marks": met / len(app) * MODULE_MARKS if app else None,
        })
    scored = [m for m in mods if m["marks"] is not None]
    raw = sum(m["marks"] for m in scored) / (len(scored) * MODULE_MARKS) * 100 if scored else 0.0
    return {
        "results": res, "modules": mods, "overall": round1(raw), "raw": raw, "band": band(raw),
        "unanswered": [q["id"] for q in questions
                       if not res[q["id"]]["status"] or res[q["id"]].get("needsReason") or res[q["id"]].get("conflict")],
        "gaps": [{"id": q["id"], "module": q.get("module"), "reason": res[q["id"]]["reason"],
                  "proofFailed": bool(res[q["id"]].get("proofFailed"))}
                 for q in questions if res[q["id"]]["status"] in ("N", "D")],
    }


def evaluate_first(questions: list[dict], answers: dict, fixed: frozenset[str] | set[str] = frozenset()) -> dict:
    """First look: 10 yes/no questions, 10 marks each. A question that depends on a "No" counts as "No".
    fixed: question IDs to treat as Yes (projection only; answers are not changed)."""
    res: dict[str, dict] = {}
    for i, q in enumerate(questions):
        a = answers.get(q["id"]) or {}
        dep = q.get("dependsOn")
        if dep and dep in res and res[dep]["status"] == "N":
            n = next(j for j, x in enumerate(questions) if x["id"] == dep) + 1
            res[q["id"]] = {"status": "N", "locked": True, "reason": f"Counted as No, because question {n} is No", "problems": []}
        elif q["id"] in fixed:
            res[q["id"]] = {"status": "A", "locked": False, "reason": "", "problems": [], "fixed": True}
        else:
            status = a.get("status") if a.get("status") in ("A", "N") else None
            res[q["id"]] = {"status": status, "locked": False, "reason": "", "problems": [],
                            "needsLink": bool(q.get("linkLabel") and status == "A" and not _text(a.get("link")))}
    met = sum(1 for q in questions if res[q["id"]]["status"] == "A")
    raw = met / len(questions) * 100
    return {
        "results": res, "modules": [], "overall": round1(raw), "raw": raw, "band": band(raw),
        "unanswered": [q["id"] for q in questions if not res[q["id"]]["status"] or res[q["id"]].get("needsLink")],
        "gaps": [{"id": q["id"], "module": None, "reason": res[q["id"]]["reason"], "proofFailed": False}
                 for q in questions if res[q["id"]]["status"] == "N"],
    }
