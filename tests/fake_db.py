"""In-memory stand-in for db.py (same functions), so the page tests run without MySQL."""
from datetime import datetime
from decimal import Decimal

USERS, PROFILES, ANSWERS, DETAILS, SUBS, MODS, GAPS = {}, {}, {}, {}, [], [], []
SNAPS, PLANS, SESSIONS = {}, {}, {}
ADMIN_LOG, REQUESTS, DOCS, CONSENTS = [], [], [], []
SESSION_DAYS = 30


class EmailTaken(Exception):
    pass


def config_problem():
    return None


def ensure_schema():
    pass


def create_user(name, email, phone, org, password_hash, consent=None):
    if any(u["email"] == email for u in USERS.values()):
        raise EmailTaken
    uid = max(USERS, default=0) + 1
    USERS[uid] = dict(id=uid, name=name, email=email, phone=phone, org_name=org, password_hash=password_hash,
                      role="ngo", active=1, must_change_password=0, last_login_at=None, created_at=datetime.now())
    if consent:
        _consent(uid, email, consent, "given")
    return uid


def _consent(uid, email, c, action):
    import privacy
    CONSENTS.append(dict(user_id=uid, email_sha256=privacy.email_sha256(email), purpose=c["purpose"], action=action,
                         notice_version=c["notice_version"], notice_sha256=c.get("notice_sha256"),
                         consent_text=c.get("consent_text"), source=c["source"], created_at=datetime.now()))


def consents(uid):
    return [dict(c) for c in CONSENTS if c["user_id"] == uid]


def backfill_consents():
    return 0


def get_user_by_email(email):
    return next((dict(u) for u in USERS.values() if u["email"] == email), None)


def get_user(uid):
    return dict(USERS[uid]) if uid in USERS else None


def update_password(uid, h):
    USERS[uid]["password_hash"] = h
    USERS[uid]["must_change_password"] = 0


def email_verified(uid):
    return bool(USERS[uid].get("email_verified_at"))


def mark_email_verified(uid):
    USERS[uid]["email_verified_at"] = datetime.now()


def mark_login(uid):
    USERS[uid]["last_login_at"] = datetime.now()


def user_status(uid, token=None):
    u = USERS.get(uid)
    if not u:
        return None
    return {k: u[k] for k in ("role", "active", "must_change_password")} | {
        "session_ok": int(SESSIONS.get(token) == uid) if token else None}  # 0/1 like MySQL's EXISTS; db.py makes it bool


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
    sid = max((x["id"] for x in SUBS), default=0) + 1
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
    for t in (USERS, PROFILES, ANSWERS, DETAILS, SNAPS, PLANS, SESSIONS):
        t.clear()
    for t in (SUBS, MODS, GAPS, ADMIN_LOG, REQUESTS, DOCS, CONSENTS):
        t.clear()


def load_plan(uid, form):
    return {q: dict(v) for (u, f, q), v in PLANS.items() if u == uid and f == form}


def save_plan_item(uid, form, qid, quarter, owner, progress):
    PLANS[(uid, form, qid)] = {"quarter": quarter, "owner": owner, "progress": progress}


def submission_gaps(sid):
    return [dict(g) for g in GAPS if g["submission_id"] == sid]


def admin_users():
    return [{k: u[k] for k in ("id", "name", "email", "phone", "org_name", "role", "active", "must_change_password",
                               "last_login_at", "created_at")} |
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


def create_session(uid):
    import secrets
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = uid
    return token


def session_user(token):
    uid = SESSIONS.get(token)
    return dict(USERS[uid]) if uid in USERS and USERS[uid]["active"] else None


def delete_session(token):
    SESSIONS.pop(token, None)


def delete_other_sessions(uid, keep):
    for t in [t for t, u in SESSIONS.items() if u == uid and t != keep]:
        del SESSIONS[t]


# ---------- Admin: managing accounts ----------
class LastAdmin(Exception):
    pass


def _log(admin_id, uid, action, detail=""):
    ADMIN_LOG.append(dict(admin_id=admin_id, user_id=uid, action=action, detail=detail, created_at=datetime.now()))


def _end_sessions(uid):
    for t in [t for t, u in SESSIONS.items() if u == uid]:
        del SESSIONS[t]


def _other_active_admins(uid):
    return sum(1 for u in USERS.values() if u["role"] == "admin" and u["active"] and u["id"] != uid)


def admin_reset_password(admin_id, uid, h):
    USERS[uid].update(password_hash=h, must_change_password=1)
    _end_sessions(uid)
    _log(admin_id, uid, "reset_password", "Temporary password set")


def admin_set_active(admin_id, uid, active):
    if not active and USERS[uid]["role"] == "admin" and _other_active_admins(uid) == 0:
        raise LastAdmin
    USERS[uid]["active"] = int(active)
    if not active:
        _end_sessions(uid)
    _log(admin_id, uid, "turn_on" if active else "turn_off")


def admin_set_role(admin_id, uid, role):
    if role == "ngo" and _other_active_admins(uid) == 0:
        raise LastAdmin
    USERS[uid]["role"] = role
    _log(admin_id, uid, "make_admin" if role == "admin" else "remove_admin")


def admin_sign_out_everywhere(admin_id, uid):
    _end_sessions(uid)
    _log(admin_id, uid, "sign_out")


def admin_activity(limit=300):
    out = []
    for e in reversed(ADMIN_LOG[-limit:]):
        a, u = USERS[e["admin_id"]], USERS.get(e["user_id"], {})
        out.append(dict(created_at=e["created_at"], admin=a["name"], admin_email=a["email"], action=e["action"],
                        detail=e["detail"], org_name=u.get("org_name"), email=u.get("email")))
    return out


# ---------- Expert-Guided Assessment ----------
class SlotTaken(Exception):
    pass


class RequestOpen(Exception):
    pass


OPEN = ("interested", "accepted")


def assist_latest(uid):
    mine = [r for r in REQUESTS if r["user_id"] == uid]
    return dict(mine[-1]) if mine else None


def slots_taken(day):
    return [r["slot"] for r in REQUESTS if r["call_date"] == day and r["status"] in OPEN and r["slot"]]


def assist_create(uid, contact_by, call_date, slot, note, consent=None):
    if any(r["user_id"] == uid and r["status"] in OPEN for r in REQUESTS):
        raise RequestOpen
    if contact_by == "Phone" and slot in slots_taken(call_date):
        raise SlotTaken
    rid = len(REQUESTS) + 1
    phone = contact_by == "Phone"
    REQUESTS.append(dict(id=rid, user_id=uid, status="interested", contact_by=contact_by,
                         call_date=call_date if phone else None, slot=slot if phone else None, note=note or "",
                         asked_at=datetime.now(), updated_at=datetime.now()))
    if consent:
        _consent(uid, USERS[uid]["email"], consent, "given")
    return rid


def admin_assist_requests():
    return [dict(r, org_name=USERS[r["user_id"]]["org_name"], name=USERS[r["user_id"]]["name"],
                 email=USERS[r["user_id"]]["email"], phone=USERS[r["user_id"]]["phone"]) for r in reversed(REQUESTS)]


def admin_assist_set_status(admin_id, rid, status):
    r = next(x for x in REQUESTS if x["id"] == rid)
    if r["status"] not in (("interested",) if status == "accepted" else OPEN):
        return {"changed": False, "copied": False}
    r["status"] = status
    uid = r["user_id"]
    copied = status == "accepted" and not any(u == uid and f == "guided" for (u, f, q) in ANSWERS)
    if copied:
        for (u, f, q), a in list(ANSWERS.items()):
            if u == uid and f == "detailed":
                ANSWERS[(u, "guided", q)] = dict(a)
        for (u, f, q, k), v in list(DETAILS.items()):
            if u == uid and f == "detailed":
                DETAILS.setdefault((u, "guided", q, k), v)
    _log(admin_id, uid, f"guided_{status}", f"Expert-Guided request {rid}")
    return {"changed": True, "copied": copied}


def documents(uid, kind):
    return [dict(d) for d in DOCS if d["user_id"] == uid and d["kind"] == kind]


def document_add(uid, kind, ref, name, size, stored_name, added_by):
    did = max([d["id"] for d in DOCS], default=0) + 1
    DOCS.append(dict(id=did, user_id=uid, kind=kind, ref=ref, name=name, size=size, stored_name=stored_name,
                     added_by=added_by, created_at=datetime.now()))
    if added_by != uid:
        _log(added_by, uid, "add_report", f"{ref}: {name}")
    return did


def document_get(did, uid):
    return next((dict(d) for d in DOCS if d["id"] == did and d["user_id"] == uid), None)


def document_delete(did, uid, by):
    d = next((d for d in DOCS if d["id"] == did and d["user_id"] == uid), None)
    if not d:
        return None
    DOCS.remove(d)
    return d["stored_name"]


class CannotErase(Exception):
    pass


def admin_erase_user(admin_id, uid, notice_version):
    u = USERS.get(uid)
    if not u:
        return []
    if u["role"] == "admin" or uid == admin_id:
        raise CannotErase("Remove the admin role first. Your own account cannot be erased here.")
    if any(x["admin_id"] == uid for x in ADMIN_LOG):
        raise CannotErase("This person made admin changes, which the activity log must keep. Ask a developer.")
    for p in sorted({c["purpose"] for c in CONSENTS if c["user_id"] == uid and c["action"] == "given"}):
        _consent(uid, u["email"], {"purpose": p, "notice_version": notice_version, "source": "erasure"}, "withdrawn")
    files = [d["stored_name"] for d in DOCS if d["user_id"] == uid]
    for c in CONSENTS:
        if c["user_id"] == uid:
            c["user_id"] = None
    for x in ADMIN_LOG:
        if x["user_id"] == uid:
            if x["action"] != "erase_account":
                x["detail"] = "[erased]"
            x["user_id"] = None
    for table in (ANSWERS, DETAILS, PLANS):
        for k in [k for k in table if k[0] == uid]:
            del table[k]
    PROFILES.pop(uid, None)
    sids = {x["id"] for x in SUBS if x["user_id"] == uid}
    SUBS[:] = [x for x in SUBS if x["user_id"] != uid]
    MODS[:] = [m for m in MODS if m.get("submission_id") not in sids]
    GAPS[:] = [g for g in GAPS if g.get("submission_id") not in sids]
    for sid in sids:
        SNAPS.pop(sid, None)
    REQUESTS[:] = [r for r in REQUESTS if r["user_id"] != uid]
    DOCS[:] = [d for d in DOCS if d["user_id"] != uid]
    _end_sessions(uid)
    del USERS[uid]
    _log(admin_id, None, "erase_account", f"Account {uid} erased on request ({len(files)} files)")
    return files
