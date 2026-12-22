import streamlit as st

import db
import ui
from questions import MODULES

user = ui.user()

# Which form: set by the home page, or picked here.
if "form_pick" not in st.session_state:
    st.session_state.form_pick = st.session_state.get("form_choice", "first")
form = st.segmented_control("Form", list(ui.FORMS), format_func=lambda k: ui.FORMS[k]["name"],
                            key="form_pick", required=True, label_visibility="collapsed")
st.session_state.form_choice = form

qs = ui.questions_for(form)
answers = ui.answers(form)
profile = ui.profile()
result = ui.compute(form, answers, profile)
todo = st.session_state.get(f"todo_{form}", False)
missing = set(result["unanswered"])

st.title(ui.FORMS[form]["name"])
done = len(qs) - len(missing)
st.progress(done / len(qs), text=f"**{done} of {len(qs)} answered** · :gray[saved automatically]")

flash = st.session_state.pop(f"flash_{form}", None)
if flash:
    st.error(flash, icon=":material/error:")


def submit() -> None:
    """Score the answers stored in MySQL (not the screen) and save the submission."""
    stored = db.load_answers(user["id"], form)
    st.session_state.answers[form] = stored
    r = ui.compute(form, stored, ui.profile())
    if r["unanswered"]:
        st.session_state[f"todo_{form}"] = True
        n = len(r["unanswered"])
        st.session_state[f"flash_{form}"] = (f"{n} {'question still needs' if n == 1 else 'questions still need'} "
                                             "an answer. They are marked “Needs an answer”.")
        first_missing = next(q for q in qs if q["id"] == r["unanswered"][0])
        if form != "first":
            st.session_state[f"goto_{form}"] = first_missing["module"]
        st.rerun()
    db.save_submission(user["id"], form, r, len(qs))
    st.session_state[f"todo_{form}"] = False
    st.session_state.form_choice = form
    st.switch_page("app_pages/result.py")


if form == "first":
    for i, q in enumerate(qs):
        ui.question_card(form, q, result["results"][q["id"]], i + 1, todo and q["id"] in missing)
    if st.button("Submit and see score", type="primary", icon=":material/send:"):
        submit()
    st.stop()

# ---------- Quick / Detailed: one section at a time ----------
modules = [m for m in MODULES if any(q["module"] == m["id"] for q in qs)]
sections = ["profile"] + [m["id"] for m in modules]
sec_key = f"section_{form}"
goto = st.session_state.pop(f"goto_{form}", None)
if goto:
    st.session_state[sec_key] = goto
elif sec_key not in st.session_state:  # open the first section with unanswered questions
    pending = next((m["id"] for m in result["modules"] if m["pending"]), modules[0]["id"])
    st.session_state[sec_key] = pending if ui.profile_done(profile) else "profile"


def section_label(s: str) -> str:
    if s == "profile":
        return "Organisation details" + ("" if ui.profile_done(profile) else " (needed first)")
    in_mod = [q for q in qs if q["module"] == s]
    answered = sum(1 for q in in_mod if q["id"] not in missing)
    return f"{ui.MODULE_NAME[s]} · {answered}/{len(in_mod)}"


nav, body = st.columns([1, 3], gap="large")
with nav:
    with st.container(border=True, key="card_nav"):
        section = st.radio("Section", sections, format_func=section_label, key=sec_key)

with body:
    if section == "profile" or not ui.profile_done(profile):
        if section != "profile":
            st.warning("Fill in your organisation details first. They decide which parameters apply to you.")
        st.subheader("Organisation details", icon=":material/apartment:")
        st.caption("These decide which parameters apply to you. They are not scored.")
        with st.container(key="card_form_profile"), st.form("profile_form"):
            values = {}
            for k, label, opts in ui.PROFILE_FIELDS:
                if opts:
                    cur = profile.get(k)
                    values[k] = st.selectbox(label, opts, index=opts.index(cur) if cur in opts else None,
                                             placeholder="Choose")
                else:
                    cur = profile.get(k)
                    values[k] = st.number_input(label, min_value=0, step=1, value=None if cur in (None, "") else int(cur),
                                                placeholder="Enter a whole number")
            saved = st.form_submit_button("Save and continue", type="primary")
        if saved:
            if any(v in (None, "") for v in values.values()):
                st.error("Please answer all five to continue.")
            else:
                db.save_profile(user["id"], values)
                st.session_state.profile = values
                st.session_state[f"goto_{form}"] = modules[0]["id"]
                st.rerun()
        st.stop()

    st.subheader(ui.MODULE_NAME[section], icon=ui.MODULE_ICON[section])
    for q in [q for q in qs if q["module"] == section]:
        ui.question_card(form, q, result["results"][q["id"]], 0, todo and q["id"] in missing)

    idx = sections.index(section)
    nxt = sections[idx + 1] if idx + 1 < len(sections) else None
    with st.container(horizontal=True):
        if nxt and st.button(f"Next: {ui.MODULE_NAME[nxt]}", type="primary", icon=":material/arrow_forward:"):
            st.session_state[f"goto_{form}"] = nxt
            st.rerun()
        if st.button("Submit and see score", type="secondary" if nxt else "primary", icon=":material/send:"):
            submit()
