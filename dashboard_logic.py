"""Score dashboard: every calculation, as plain Python (no Streamlit), so it can be tested on its own.

Input is the stored result of a submission: {"overall", "band", "results"}, where results maps each
question id to {status, locked, reason, proofFailed, problems}. The scoring rules are not changed here:
this module only reads that result and works out what the dashboard shows.

Wording comes from data/dashboard_items.csv (one row per question: level, short name, the finding when
the point is missing, and what to do).
"""

from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path

import scoring

# ---------- Settings you may edit ----------

# Must-have documents per form, in the order their tiles are shown.
MUST_HAVE = {
    "detailed": ["C01", "C10", "C04", "C05", "C08", "C37", "C11", "C27", "C31", "C22", "C38", "C44"],
    "quick": ["C04", "C05", "C06", "C27", "C31", "C22", "C38", "C44"],
    "first": [],
}
MUST_HAVE["guided"] = MUST_HAVE["detailed"]  # the same questions, with documents uploaded
RENEW_NOW = ("C04", "C05")  # an expiring 12AB or 80G gets "Renewal is due now"
DUE_DAYS = 183              # an expiry this many days away or fewer gets the amber tile

# ---------- Fixed labels ----------

ITEMS_CSV = Path(__file__).parent / "data" / "dashboard_items.csv"
# Action types, in the order the growth chart adds them
GROUPS = {"details": "Correct the details", "draft": "Finish applied or draft", "law": "Required by law",
          "donor": "Donors and auditors expect", "good": "Good practice"}
GROUP_BY_LEVEL = {1: "law", 2: "donor", 3: "good"}
# The v1.8 answer labels (P: marked Available, but the key details do not count yet)
STATUS_LABEL = {"A": "Available", "N": "Not Available", "D": "Applied/Draft", "P": "Details to correct", "X": "NA"}
FIRST_LABEL = {"A": "Yes", "N": "No"}
FIRST_AREAS = [{"id": "web", "name": "Website"}, {"id": "social", "name": "Social media"}]
BAND_LABEL = {"high": "90% or above", "mid": "75% to 89.9%", "low": "Below 75%"}

_EPS = 2.220446049250313e-16  # JavaScript's Number.EPSILON: rounds like the reference page


# ---------- Small helpers ----------

def r1(n: float) -> float:
    """One decimal, half up, for display only (66.866 -> 66.9). Calculations keep full precision."""
    return math.floor((n + _EPS) * 10 + 0.5) / 10


def num(n: float) -> str:
    """A rounded number as text without a trailing .0 (60.0 -> "60", 66.9 -> "66.9")."""
    return f"{r1(n):g}"


def join_names(names: list[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def some(names: list[str], n: int) -> str:
    """At most n names, then "and k more" (never "and 1 more": that name is shown instead)."""
    return ", ".join(names[:n]) + f" and {len(names) - n} more" if len(names) > n + 1 else join_names(names)


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def show_date(iso: str) -> str:
    """2027-04-22 -> 22 Apr 2027."""
    d = date.fromisoformat(str(iso)[:10])
    return f"{d.day} {d:%b %Y}"


def load_items(path: str | Path = ITEMS_CSV) -> dict[str, dict]:
    """id -> {level, short_name, finding_when_missing, what_to_do}. The file has a UTF-8 BOM."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["id"]: {"level": int(r["level"]), "short_name": r["short_name"],
                          "finding_when_missing": r["finding_when_missing"], "what_to_do": r["what_to_do"]}
                for r in csv.DictReader(f)}


def adapt(engine_result: dict) -> dict:
    """The app's scoring engine output -> the stored-result shape this module reads."""
    return {"overall": engine_result["overall"], "band": engine_result["band"],
            "results": {qid: {"status": r.get("status"), "locked": bool(r.get("locked")), "reason": r.get("reason", ""),
                              "proofFailed": bool(r.get("proofFailed")), "problems": list(r.get("problems") or [])}
                        for qid, r in engine_result["results"].items()}}


# ---------- The analysis ----------

def analyse(form: str, result: dict, questions: list[dict], modules: list[dict], items: dict[str, dict]) -> dict:
    """Everything the dashboard shows for one submission.

    form: "first", "quick" or "detailed". questions: that form's questions (id, text, meaning, note,
    module, dependsOn). modules: [{id, name}] in display order.
    """
    first = form == "first"
    res = result["results"]
    qs = [q for q in questions if q["id"] in res]
    by_id = {q["id"]: q for q in qs}

    def area_of(q: dict) -> str:
        return ("web" if int(q["id"][1:]) < 8 else "social") if first else q["module"]

    areas = [a for a in (FIRST_AREAS if first else modules) if any(area_of(q) == a["id"] for q in qs)]
    status = {q["id"]: "P" if res[q["id"]].get("proofFailed") else (res[q["id"]].get("status") or "N") for q in qs}

    # Score: every area counts equally (areas where everything is X are left out); First look: every question.
    groups_for_score = [qs] if first else [[q for q in qs if q["module"] == a["id"]] for a in areas]

    # "Only if the other is not met" pairs (C13 after C12, C30 after C29): as in the engine, once the main
    # parameter is set to A in a what-if, its partner no longer applies.
    partner_of = {q["id"]: q["onlyIfNotMet"] for q in qs if q.get("onlyIfNotMet") in by_id}

    def score(m: dict[str, str]) -> float:
        m = {k: "X" if partner_of.get(k) and m[partner_of[k]] == "A" else v for k, v in m.items()}
        parts = []
        for lst in groups_for_score:
            app = [q for q in lst if m[q["id"]] != "X"]
            if app:
                parts.append(sum(m[q["id"]] == "A" for q in app) / len(app))
        return sum(parts) / len(parts) * 100 if parts else 0.0

    # Gaps: a locked gap that depends on another question follows the first unlocked question up its chain.
    gaps, follow = [], {}
    for q in qs:
        if status[q["id"]] not in "NDP":
            continue
        if res[q["id"]].get("locked") and q.get("dependsOn"):
            k = q["dependsOn"]
            while k in by_id and res[k].get("locked") and by_id[k].get("dependsOn"):
                k = by_id[k]["dependsOn"]
            follow.setdefault(k, []).append(q)
        else:
            gaps.append(q)

    base = score(status)
    must = MUST_HAVE.get(form, [])
    actions = []
    for q in gaps:
        qid, item, st, r = q["id"], items[q["id"]], status[q["id"]], res[q["id"]]
        f = follow.get(qid, [])
        own = score({**status, qid: "A"}) - base
        total = score({**status, qid: "A", **{x["id"]: "A" for x in f}}) - base
        kinds = [p.get("kind") for p in r.get("problems") or []]
        if st == "P":
            found = item["short_name"] + ": " + ". ".join(p.get("msg", "") for p in r.get("problems") or [])
            todo = (item["what_to_do"] if "contradicts" in kinds else "Renew it, then enter the new date." if "expired" in kinds
                    else "Enter the missing details from the document." if "missing" in kinds
                    else "Check the document and correct the entry.")
            group = "details"
        elif st == "D":
            found = item["short_name"] + ": applied or in draft, not final yet"
            todo = "Follow up until it is final, then mark it Available."
            group = "draft"
        else:
            found, todo, group = item["finding_when_missing"], item["what_to_do"], GROUP_BY_LEVEL[item["level"]]
        actions.append({
            "id": qid, "question": q, "area": area_of(q), "status": st, "level": item["level"],
            "short_name": item["short_name"], "finding": found, "todo": todo, "group": group,
            "type": GROUPS[group], "must_have": qid in must, "own": own, "extra": total - own,
            "gain": r1(own), "follow_on_gain": r1(total - own), "follow_ons": [x["id"] for x in f],
            "follow_on_names": [items[x["id"]]["short_name"] for x in f],
        })
    # Order: must-haves, then level, then larger total gain (First look: gain only). sort() is stable,
    # so ties keep question order.
    if first:
        actions.sort(key=lambda a: (not a["must_have"], -round(a["own"] + a["extra"], 6)))
    else:
        actions.sort(key=lambda a: (not a["must_have"], a["level"], -round(a["own"] + a["extra"], 6)))

    cards = []
    for a in areas:
        lst = [q for q in qs if area_of(q) == a["id"]]
        app = [q for q in lst if status[q["id"]] != "X"]
        met = sum(status[q["id"]] == "A" for q in app)
        acts = [x for x in actions if x["area"] == a["id"]]
        cards.append({"id": a["id"], "name": a["name"], "questions": [q["id"] for q in lst], "applicable": len(app),
                      "in_place": met, "percent": r1(met / len(app) * 100) if app else None,
                      "raw": met / len(app) * 100 if app else None, "actions": acts,
                      "missing": [x["short_name"] for x in acts]})

    # Growth: set each type's actions and follow-ons to A, in GROUPS order, and record the score.
    m, growth, at = dict(status), [], base
    for k in GROUPS:
        lst = [x for x in actions if x["group"] == k]
        if not lst:
            continue
        for x in lst:
            for qid in [x["id"], *x["follow_ons"]]:
                m[qid] = "A"
        to = score(m)
        growth.append({"group": k, "label": GROUPS[k], "actions": len(lst),
                       "follow_ons": sum(len(x["follow_ons"]) for x in lst), "from": at, "to": to,
                       "score_after": r1(to), "added": r1(r1(to) - r1(at))})
        at = to

    counts = {k: sum(v == k for v in status.values()) for k in STATUS_LABEL}
    return {
        "form": form, "first": first, "score": base, "score_shown": scoring.round1(base), "band": result.get("band"),
        "status": status, "status_counts": {k: n for k, n in counts.items() if n},
        "areas": cards, "actions": actions, "growth": [] if first else growth,
        "must_have": must, "items": {q["id"]: items[q["id"]] for q in qs}, "questions": by_id,
    }


# ---------- Text for the summary card ----------

def headline(d: dict) -> str:
    # score_shown is rounded down (as on Home, Admin and the CSVs), so it never reads 75 or 90 before that
    # band is reached: the number, the band pill and this headline always agree
    n = d["score_shown"]
    musts = sum(a["must_have"] for a in d["actions"])
    if n >= 90:
        return f"High score, but {plural(musts, 'must-have')} still to fix" if musts else "Strong on almost every point"
    target = 75 if n < 75 else 90
    return f"{'Needs work' if n < 75 else 'Good base'}: {num(target - n)} points short of {target}%"


def summary_lines(d: dict) -> list[tuple[str, str]]:
    """(label, text) lines under the headline: Strongest, Weakest, Fix first, Quick win (or Next)."""
    out = []
    ranked = sorted((c for c in d["areas"] if c["percent"] is not None), key=lambda c: -c["percent"])
    if ranked and ranked[0]["percent"] != ranked[-1]["percent"]:
        hi, lo = ranked[0], ranked[-1]
        top = [c for c in ranked if c["percent"] == hi["percent"]]
        low = [c for c in ranked if c["percent"] == lo["percent"]]
        out.append(("Strongest", f"{join_names([c['name'] for c in top])}, {num(hi['percent'])}%"
                                 f"{' each' if len(top) > 1 else ''}"))
        if len(low) > 1:
            out.append(("Weakest", f"{join_names([c['name'] for c in low])}, {num(lo['percent'])}% each"))
        else:
            out.append(("Weakest", f"{lo['name']}, {num(lo['percent'])}%"
                                   + (f". Missing: {some(lo['missing'], 2)}" if lo["missing"] else "")))
    musts = [a for a in d["actions"] if a["must_have"]]
    if musts:
        out.append(("Fix first", some([a["short_name"] for a in musts], 4)))
    elif d["actions"]:
        a0 = d["actions"][0]
        out.append(("Fix first", f"{a0['short_name']}. {plural(len(a0['follow_ons']), 'other point')} cannot count "
                                 "until this is done" if a0["follow_ons"]
                    else some([a["short_name"] for a in d["actions"][:3]], 3)))
    details = next((g for g in d["growth"] if g["group"] == "details"), None)
    if details:
        n = details["actions"]
        out.append(("Quick win", f"{plural(n, 'item')} marked Available {'does' if n == 1 else 'do'} not count yet, "
                                 "because the details are missing, expired or do not match. Correcting them can add "
                                 f"up to {num(details['to'] - details['from'])} points"))
    if not d["actions"]:
        out.append(("Next", "Keep documents current and check again before the next renewal"))
    return out


# ---------- Tiles: must-have documents, or the 10 First look points ----------

def validity(q: dict, answers: dict, profile: dict, today: str) -> dict | None:
    """Expiry note for a must-have that is in place (Detailed only): from its expiry date in the answers."""
    legal = (profile or {}).get("legal")
    field = next((f for f in q.get("fields") or [] if f.get("type") == "e"
                  and (not f.get("onlyFor") or f["onlyFor"] == legal)), None)
    value = field and ((answers.get(q["id"]) or {}).get("info") or {}).get(field["key"])
    if not value:
        return None
    try:
        days = (date.fromisoformat(str(value)[:10]) - date.fromisoformat(str(today)[:10])).days
    except ValueError:
        return None
    if days < 0:
        return None
    if days <= DUE_DAYS:
        return {"due": True, "text": f"Expires {show_date(value)}. "
                                     + ("Renewal is due now" if q["id"] in RENEW_NOW else "Plan the renewal now")}
    return {"due": False, "text": f"Valid until {show_date(value)}"}


def tiles(d: dict, answers: dict | None = None, profile: dict | None = None, today: str | None = None) -> list[dict]:
    """[{id, name, status, note, due}]: must-haves (Quick, Detailed) or all 10 points (First look)."""
    acts = {a["id"]: a for a in d["actions"]}
    out = []
    for qid in ([q for q in d["questions"]] if d["first"] else d["must_have"]):
        st = d["status"].get(qid)
        if not st:
            continue
        name = d["items"][qid]["short_name"]
        v = (validity(d["questions"][qid], answers or {}, profile or {}, today)
             if st == "A" and d["form"] in ("detailed", "guided") and today else None)
        a = acts.get(qid)
        if v:
            note = v["text"]
        elif st == "P":
            note = a["finding"][len(name) + 2:] if a else STATUS_LABEL["P"]
        elif d["first"]:
            note = "Yes" if st == "A" else a["finding"] if a else "Counts once the first point is Yes"
        else:
            note = STATUS_LABEL[st]
        out.append({"id": qid, "name": name, "status": st, "note": note, "due": bool(v and v["due"])})
    return out


# ---------- Score trend: one point per submission (v1.8 "Your score trend") ----------

def trend(points: list[dict], areas: list[dict]) -> dict:
    """points: oldest first, [{"day": "2026-12-23", "score": 66.2, "areas": {area id: percent or None}}].
    areas: [{id, name}] for the table columns. Returns the sentence under the heading and the table rows,
    newest first, each change shown against the submission before it."""
    if not points:
        return {"say": "", "rows": []}

    def change(a, b) -> str:
        if a is None or b is None or r1(a) == r1(b):
            return ""
        return f" ({'+' if a > b else '−'}{num(abs(r1(r1(a) - r1(b))))})"

    last = points[-1]
    if len(points) > 1:
        prev = points[-2]
        diff = r1(r1(last["score"]) - r1(prev["score"]))
        say = ("No change" if diff == 0 else f"{'Up' if diff > 0 else 'Down'} {num(abs(diff))} "
               f"{'point' if abs(diff) == 1 else 'points'}") + f" since {show_date(prev['day'])}."
    else:
        say = "This is your first score. Your trend builds up each time you submit."
    rows = []
    for i, p in enumerate(points):
        before = points[i - 1] if i else None
        row = {"Submitted on": show_date(p["day"]),
               "Overall": f"{num(r1(p['score']))}%" + (change(p["score"], before["score"]) if before else "")}
        for a in areas:
            v = p["areas"].get(a["id"])
            b = before["areas"].get(a["id"]) if before else None
            row[a["name"]] = "NA" if v is None else f"{num(r1(v))}%" + change(v, b)
        rows.append(row)
    return {"say": say, "rows": rows[::-1]}


def area_word(d: dict) -> str:
    """What a score group is called: the 8 dimensions of the diagnostics, or First look's two areas."""
    return "area" if d["first"] else "dimension"


def filter_actions(d: dict, area: str | None = None, group: str | None = None) -> list[dict]:
    return [a for a in d["actions"] if (not area or a["area"] == area) and (not group or a["group"] == group)]
