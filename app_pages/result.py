"""Score dashboard: the page a user sees after submitting a form.

Where the result comes from: when a form is submitted, the answers, organisation details and that day's
date are saved with it (submission_snapshots). Here the scoring engine is run on that saved copy, with
the saved date, which gives the result as it was on submission day; dashboard_logic.adapt() puts it in
the {overall, band, results} shape and dashboard_logic.analyse() works out everything shown.
Drawing is in dashboard_view.py.
"""

import json

import streamlit as st

import dashboard_logic as D
import db
import dashboard_view as V
import report
import results as R
import ui
from questions import MODULES

viewer = ui.user()  # always the signed-in person from the session, never from the page address
# An admin may open an NGO's dashboard from the Admin page: read-only, and only after the role is checked
# here. The NGO is chosen on the Admin page (session state), never from the page address.
admin_view = st.session_state.get("admin_view") if viewer["role"] == "admin" else None
if admin_view and admin_view != viewer["id"]:
    user = db.get_user(int(admin_view))
    if user is None:
        st.session_state.pop("admin_view", None)
        st.error("That account no longer exists.", icon=":material/error:")
        st.stop()
    subs = db.user_submissions(user["id"])
    read_only = True
else:
    user = viewer
    subs = ui.submissions()  # this user's submissions only, newest first
    read_only = False
submitted = [k for k in ui.FORMS if any(s["form"] == k for s in subs)]
qp = st.query_params


def back_to_admin() -> None:
    st.session_state.pop("admin_view", None)


if read_only:
    with st.container(horizontal=True, vertical_alignment="center", key="admin_view_bar"):
        st.info(f"You are viewing the Score dashboard of **{ui.md(user['org_name'])}** as an admin. "
                "Nothing can be changed here.", icon=":material/visibility:", width="stretch")
        if st.button("Back to Admin", icon=":material/arrow_back:", key="back_to_admin", on_click=back_to_admin):
            st.switch_page("app_pages/admin.py")


def start_form(key: str) -> None:
    """Open a form (call from a button's return value, not from a callback)."""
    st.session_state.form_choice = key
    st.session_state.form_pick = key
    st.switch_page("app_pages/assessment.py")


# ---------- No form submitted yet ----------
if not submitted:
    V.style()
    V.header(user["org_name"])
    if read_only:
        st.write("This NGO has not submitted a form yet.")
        st.stop()
    st.write("No form is submitted yet. Your score appears here once you submit one.")
    if st.button(f"Start {ui.FORMS['first']['name']}", type="primary", icon=":material/arrow_forward:", icon_position="right",
                 key="start_first"):
        start_form("first")
    st.stop()


@st.cache_data(show_spinner=False)
def load_items() -> dict:
    return D.load_items()


def saved_copy(sub: dict) -> str:
    """The answers a submission was scored on, as JSON. Ownership is checked in the query (user id)."""
    snap = ui.submission_snapshot(sub["id"], user["id"])
    if snap is None:  # saved before copies were kept: the closest we have is the current answers
        answers = db.load_answers(user["id"], sub["form"]) if read_only else ui.answers(sub["form"])
        profile = db.get_profile(user["id"]) if read_only else ui.profile()
        snap = {"answers": answers, "profile": profile, "today": sub["submitted_at"].date().isoformat()}
    return json.dumps({k: snap.get(k) for k in ("answers", "profile", "today")}, sort_keys=True, default=str)


# Private results are cached under the user and submission IDs (st.cache_data is shared by all users).
@st.cache_data(max_entries=300, show_spinner="Working out your result…")
def dashboard(user_id: int, sub_id: int, form: str, snap_json: str) -> dict:
    s = json.loads(snap_json)
    questions = ui.questions_for(form)
    result = D.adapt(R.run(form, questions, s))
    return D.analyse(form, result, questions, MODULES, load_items())


@st.cache_data(max_entries=100, show_spinner=False)  # built on click: no spinner, no log noise
def pdf_bytes(user_id: int, sub_id: int, form: str, snap_json: str, org: str, when: str) -> bytes:
    d = dashboard(user_id, sub_id, form, snap_json)
    s = json.loads(snap_json)
    return report.report_pdf(d, org, ui.FORMS[form]["name"], when,
                             D.tiles(d, s["answers"], s["profile"], s["today"]),
                             documents_checked=form == "guided")


@st.cache_data(max_entries=100, show_spinner=False)  # built on click: no spinner, no log noise
def combined_bytes(user_id: int, forms: tuple, org: str) -> bytes:
    """forms: ((form, submission id, saved copy JSON, date shown), ...) for every submitted form."""
    parts = {}
    for form, sub_id, snap_json, when in forms:
        d = dashboard(user_id, sub_id, form, snap_json)
        s = json.loads(snap_json)
        parts[form] = {"d": d, "name": ui.FORMS[form]["name"], "submitted": when,
                       "tiles": D.tiles(d, s["answers"], s["profile"], s["today"])}
    return report.combined_pdf(org, parts)


uid = user["id"]
latest ={k: next(s for s in subs if s["form"] == k) for k in submitted}
for s in latest.values():  # ownership check on every load
    if s["user_id"] != uid:
        st.error("You do not have access to this result.", icon=":material/lock:")
        st.stop()
copies = {k: saved_copy(s) for k, s in latest.items()}
scores = {k: dashboard(uid, latest[k]["id"], k, copies[k])["score_shown"] for k in submitted}

# ---------- Which form ----------
if "result_pick" not in st.session_state or st.session_state.result_pick not in submitted:
    wanted = qp.get("form") or st.session_state.get("form_choice")
    st.session_state.result_pick = wanted if wanted in submitted else submitted[0]

V.style()
with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom", gap="medium"):
    head = st.container(width="content")
    form = st.segmented_control("Form", submitted, key="result_pick", required=True, label_visibility="collapsed",
                                wrap=True,  # phones: options wrap instead of scrolling out of view
                                format_func=lambda k: f"{ui.FORMS[k]['name']} {D.num(scores[k])}%")
st.session_state.form_choice = form
if qp.get("form") != form:  # a page refresh reopens this form
    qp["form"] = form

sub = latest[form]
sid, snap_json = sub["id"], copies[form]
snap = json.loads(snap_json)
when = D.show_date(sub["submitted_at"].date().isoformat())
d = dashboard(uid, sid, form, snap_json)
with head:
    V.header(user["org_name"], when)

# ---------- Filters, "show all" and the question to open live in session state ----------
area_key, type_key, all_key = f"dash_area_{form}", f"dash_type_{form}", f"dash_all_{form}"


def see_area(area: str) -> None:
    """"See n actions": filter the action plan to this area, show all of it, and scroll to it."""
    st.session_state[area_key] = area
    st.session_state[type_key] = ""
    st.session_state[all_key] = True
    st.session_state["dash_scroll"] = f"dash_card_plan_{form}"


def open_question(qid: str) -> None:
    """"Update this answer": open the form at this question (its section first, then scrolled to it)."""
    st.session_state.form_choice = form
    st.session_state.form_pick = form
    if form != "first":
        st.session_state[f"goto_{form}"] = d["questions"][qid]["module"]
    st.session_state.focus_q = qid


def go_to_form() -> None:
    st.switch_page("app_pages/assessment.py")


def trend_points(form: str) -> list[dict]:
    """Every submission of this form, oldest first (the last 24). Each is scored again from its saved copy
    with today's rules, so the latest point is the score shown above; a submission saved before copies were
    kept shows the score stored with it."""
    points = []
    for s in [s for s in subs if s["form"] == form][:24][::-1]:
        day = s["submitted_at"].date().isoformat()
        copy = ui.submission_snapshot(s["id"], uid)
        if copy is not None:
            dd = d if s["id"] == sid else dashboard(uid, s["id"], form, saved_copy(s))
            points.append({"day": day, "score": dd["score_shown"], "areas": {c["id"]: c["raw"] for c in dd["areas"]}})
        else:
            mods = ui.submission_detail(s["id"])[0]
            points.append({"day": day, "score": float(s["overall"]),
                           "areas": {m["module_id"]: None if m["percent"] is None else float(m["percent"])
                                     for m in mods}})
    return points


# Update is offered while the form can be filled in (Expert-Guided only while Asteya's engagement is open)
can_fill = not read_only and form in ui.fill_forms()

V.summary(d)
V.tiles(d, D.tiles(d, snap["answers"], snap["profile"], snap["today"]))
V.areas(d, see_area)
V.trend(d, trend_points(form))
V.growth_chart(d)
V.action_plan(d, area_key, type_key, all_key, open_question if can_fill else None, go_to_form)
V.all_answers(d)

with st.container(horizontal=True, gap="small"):
    if can_fill and st.button("Update score", type="primary", icon=":material/edit_note:",
                                   key=f"update_answers_{form}"):
        start_form(form)
    st.download_button("Download PDF", lambda: pdf_bytes(uid, sid, form, snap_json, user["org_name"], when),
                       file_name=f"score_dashboard_{form}_{sub['submitted_at']:%Y%m%d}.pdf", mime="application/pdf",
                       icon=":material/picture_as_pdf:", on_click="ignore", key=f"dl_pdf_{form}")
    if len(submitted) > 1:  # every submitted form in one PDF, nothing listed twice
        all_forms = tuple((k, latest[k]["id"], copies[k], D.show_date(latest[k]["submitted_at"].date().isoformat()))
                          for k in submitted)
        newest = max(s["submitted_at"] for s in latest.values())
        st.download_button("Download combined PDF", lambda: combined_bytes(uid, all_forms, user["org_name"]),
                           file_name=f"score_dashboard_combined_{newest:%Y%m%d}.pdf", mime="application/pdf",
                           icon=":material/library_books:", on_click="ignore", key="dl_pdf_combined",
                           help="Every submitted assessment in one report, with nothing repeated.")
if form == "guided":
    st.caption("This result is based on what you entered and the documents you uploaded for Asteya to check.")
else:
    st.caption("This result is based only on what you entered. No document has been checked.")

# Pitch the Expert-Guided Assessment to an NGO without an open request
if form != "guided" and not read_only and (ui.assist() or {}).get("status") not in ("interested", "accepted"):
    ask = "Want an expert to check your documents?" if form == "detailed" else "Want an expert to help close these gaps?"
    with st.container(border=True, key="dash_card_expert"):
        c_text, c_btn = st.columns([4, 1], vertical_alignment="center")
        c_text.markdown(f"**{ask}**  \n:gray[{ui.FORMS['guided']['about']}]")
        if c_btn.button("Submit interest", icon=":material/support_agent:", key="dash_expert", width="stretch"):
            st.switch_page("app_pages/guided.py")

if st.session_state.get("dash_scroll"):
    ui.scroll_to(st.session_state.pop("dash_scroll"))
