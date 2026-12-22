"""In-memory stand-in for db.py (same functions), so the page tests run without MySQL."""
from datetime import datetime
from decimal import Decimal

USERS, PROFILES, ANSWERS, DETAILS, SUBS, MODS, GAPS = {}, {}, {}, {}, [], [], []
SNAPS, PLANS = {}, {}


class EmailTaken(Exception):
    pass


def config_problem():
    return None


def ensure_schema():
    pass


def create_user(name, email, phone, org, password_hash):
    if any(u["email"] == email for u in USERS.values()):
        raise EmailTaken
    uid = len(USERS) + 1
    USERS[uid] = dict(id=uid, name=name, email=email, phone=phone, org_name=org, password_hash=password_hash,
                      role="ngo", created_at=datetime.now())
    return uid


def get_user_by_email(email):
    return next((dict(u) for u in USERS.values() if u["email"] == email), None)


def get_user(uid):
    return dict(USERS[uid]) if uid in USERS else None


def update_password(uid, h):
    USERS[uid]["password_hash"] = h


def get_profile(uid):
    return dict(PROFILES.get(uid, {}))


def save_profile(uid, p):
    PROFILES[uid] = dict(p)


def load_answers(uid, form):
    out = {}
    for (u, f, q), a in ANSWERS.items():
        if u == uid and f == form:
            out[q] = {"status": a["status"], "naReason": a["naReason"] or "", "link": a["link"] or "", "info": {}}
    for (u, f, q, k), v in DETAILS.items():
        if u == uid and f == form:
            out.setdefault(q, {"status": None, "naReason": "", "link": "", "info": {}})["info"][k] = v or ""
    return out


def save_answer(uid, form, qid, a):
    ANSWERS[(uid, form, qid)] = {"status": a.get("status"), "naReason": a.get("naReason"), "link": a.get("link")}


def save_detail(uid, form, qid, key, value):
    DETAILS[(uid, form, qid, key)] = value


def forms_started(uid):
    return {f for (u, f, q), a in ANSWERS.items() if u == uid and a["status"]}


def save_submission(uid, form, r, questions, snapshot=None):
    import copy
    sid = len(SUBS) + 1
    SNAPS[sid] = copy.deepcopy(snapshot)
    SUBS.append(dict(id=sid, user_id=uid, form=form, overall=Decimal(str(r["overall"])), band=r["band"],
                     questions=questions, gaps_count=len(r["gaps"]), submitted_at=datetime.now()))
    for m in r["modules"]:
        MODS.append(dict(submission_id=sid, module_id=m["id"], module_name=m["name"], applicable=m["applicable"],
                         met=m["met"], percent=None if m["percent"] is None else Decimal(str(m["percent"]))))
    for g in r["gaps"]:
        GAPS.append(dict(submission_id=sid, question_id=g["id"], module_id=g["module"], reason=g["reason"],
                         proof_failed=int(g["proofFailed"])))
    return sid


def user_submissions(uid, form=None):
    return [dict(s) for s in reversed(SUBS) if s["user_id"] == uid and (form is None or s["form"] == form)]


def submission_modules(sid):
    return [dict(m) for m in MODS if m["submission_id"] == sid]


def submission_snapshot(uid, sid):
    """Only the owner's copy, like the real query (JOIN on submissions.user_id)."""
    import copy
    owner = next((s["user_id"] for s in SUBS if s["id"] == sid), None)
    return copy.deepcopy(SNAPS.get(sid)) if owner == uid else None


def reset():
    """Empty every table (between tests)."""
    for t in (USERS, PROFILES, ANSWERS, DETAILS, SNAPS, PLANS):
        t.clear()
    for t in (SUBS, MODS, GAPS):
        t.clear()


def load_plan(uid, form):
    return {q: dict(v) for (u, f, q), v in PLANS.items() if u == uid and f == form}


def save_plan_item(uid, form, qid, quarter, owner, progress):
    PLANS[(uid, form, qid)] = {"quarter": quarter, "owner": owner, "progress": progress}


def submission_gaps(sid):
    return [dict(g) for g in GAPS if g["submission_id"] == sid]


def admin_users():
    return [{k: u[k] for k in ("id", "name", "email", "phone", "org_name", "role", "created_at")} |
            {"legal_form": PROFILES.get(u["id"], {}).get("legal"), "employees": PROFILES.get(u["id"], {}).get("employees"),
             "foreign_contribution": PROFILES.get(u["id"], {}).get("fc")} for u in USERS.values()]


def _latest():
    best = {}
    for s in SUBS:
        best[(s["user_id"], s["form"])] = s
    return list(best.values())


def admin_latest_submissions():
    return [dict(s) for s in _latest()]


def admin_all_submissions():
    return [dict(s) for s in SUBS]


def admin_latest_gaps(form):
    ids = {s["id"]: s["user_id"] for s in _latest() if s["form"] == form}
    return [dict(question_id=g["question_id"], module_id=g["module_id"], proof_failed=g["proof_failed"],
                 user_id=ids[g["submission_id"]]) for g in GAPS if g["submission_id"] in ids]


def admin_latest_module_scores():
    ids = {s["id"]: s for s in _latest()}
    return [dict(m, user_id=ids[m["submission_id"]]["user_id"], form=ids[m["submission_id"]]["form"])
            for m in MODS if m["submission_id"] in ids]


def admin_answers(user_id=None):
    rows = []
    for (u, f, q), a in ANSWERS.items():
        if user_id is not None and u != user_id:
            continue
        keys = [(k, v) for (u2, f2, q2, k), v in DETAILS.items() if (u2, f2, q2) == (u, f, q)] or [(None, None)]
        for k, v in keys:
            rows.append(dict(org_name=USERS[u]["org_name"], email=USERS[u]["email"], form=f, question_id=q,
                             status=a["status"], na_reason=a["naReason"], link=a["link"], field_key=k, value=v,
                             updated_at=datetime.now()))
    return rows


# Queued autosave API (written straight away here; the real db.py writes from a background thread)
def save_answer_later(uid, form, qid, a):
    save_answer(uid, form, qid, dict(a))


def save_detail_later(uid, form, qid, key, value):
    save_detail(uid, form, qid, key, value)


def flush():
    pass


def take_write_error(uid):
    return None
