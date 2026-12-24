"""Fill in: form picker, title band with progress, then the questions.

First look shows its 10 questions on one page. Quick, Detailed and Expert-Guided go one section at a time, with a
sticky section list on the left and Previous / Next / Submit at the bottom of each section.
"""

import streamlit as st

import db
import results
import ui
from questions import MODULES

user = ui.user()

# Which form: set by the home page, or picked here.
# After a page refresh the session is new, so the form and section are read back from the address.
# Expert-Guided is offered only while Asteya's engagement is open (request accepted).
allowed = ui.fill_forms()
if "form_pick" not in st.session_state:
    url_form = st.query_params.get("form")
    st.session_state.form_pick = st.session_state.get("form_choice") or (url_form if url_form in ui.FORMS else "first")
if st.session_state.form_pick not in allowed:
    st.session_state.form_pick = "detailed" if st.session_state.form_pick == "guided" else "first"
form = st.segmented_control("Form", allowed, format_func=lambda k: ui.FORMS[k]["name"],
                            key="form_pick", required=True, label_visibility="collapsed")
st.session_state.form_choice = form
if st.query_params.get("form") != form:
    st.query_params["form"] = form

qs = ui.questions_for(form)
answers = ui.answers(form)
profile = ui.profile()
result = ui.compute(form, answers, profile)
todo = st.session_state.get(f"todo_{form}", False)
missing = set(result["unanswered"])
done = len(qs) - len(missing)
pct = round(100 * done / len(qs)) if qs else 0

ui.page_header(
    f"Fill in · {ui.FORM_SIZE[form]}", ui.FORMS[form]["name"], ui.FORMS[form]["short"],
    f'<div class="pg-stat wide"><b>{done} of {len(qs)}</b><div class="pg-bar"><i style="width:{pct}%"></i></div>'
    f'<span>answered · {pct}% · saved automatically</span></div>')

if form == "detailed" and (ui.assist() or {}).get("status") not in ("interested", "accepted"):
    st.page_link("app_pages/guided.py", label=f"Prefer to do this with an expert? See the {ui.FORMS['guided']['name']}",
                 icon=":material/support_agent:")

flash = st.session_state.pop(f"flash_{form}", None)
if flash:
    st.error(flash, icon=":material/error:")


def submit() -> None:
    """Score the answers stored in MySQL (not the screen) and save the submission."""
    if form == "guided":  # closed meanwhile: no Submit either
        ui.forget_assist()
        if (ui.assist() or {}).get("status") != "accepted":
            st.session_state["flash_guided"] = "This Expert-Guided Assessment is closed, so it cannot be submitted."
            return
    db.flush()  # write any queued autosaves first, then score what MySQL holds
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
        st.session_state["focus_q"] = first_missing["id"]  # scroll to it and outline it
        st.rerun()
    snapshot = {"answers": stored, "profile": ui.profile(), "today": ui.today(),
                "version": results.question_set_version()}
    db.save_submission(user["id"], form, r, len(qs), snapshot)
    ui.forget_submissions()
    st.session_state[f"todo_{form}"] = False
    st.session_state.form_choice = form
    st.switch_page("app_pages/result.py")


def submit_note() -> str:
    left = len(qs) - done
    return "All questions answered. Submit to see your score." if not left else \
        f"{left} question{'s' if left != 1 else ''} left. You can submit when all are answered."


if form == "first":
    if "section" in st.query_params:
        del st.query_params["section"]
    st.space("small")
    for i, q in enumerate(qs):
        ui.question_card(form, q, result["results"][q["id"]], i + 1, todo and q["id"] in missing)
    if st.session_state.get("focus_q"):
        ui.scroll_to(f"q_{form}_{st.session_state.pop('focus_q')}")
    with st.container(border=True, key="card_stepper", horizontal=True, vertical_alignment="center"):
        st.caption(submit_note(), width="stretch")
        if st.button("Submit and see score", type="primary", icon=":material/send:"):
            submit()
    st.stop()

# ---------- Quick / Detailed / Expert-Guided: one section at a time ----------
modules = [m for m in MODULES if any(q["module"] == m["id"] for q in qs)]
sections = ["profile"] + [m["id"] for m in modules]
sec_key = f"section_{form}"
goto = st.session_state.pop(f"goto_{form}", None)
if goto in sections:
    st.session_state[sec_key] = goto
elif st.session_state.get(sec_key) not in sections and st.query_params.get("section") in sections:
    st.session_state[sec_key] = st.query_params["section"]
elif st.session_state.get(sec_key) not in sections:  # open the first section with unanswered questions
    pending = next((m["id"] for m in result["modules"] if m["pending"]), modules[0]["id"])
    st.session_state[sec_key] = pending if ui.profile_done(profile) else "profile"
section = st.session_state[sec_key]
if st.query_params.get("section") != section:
    st.query_params["section"] = section

counts = {}
for m in modules:
    in_mod = [q for q in qs if q["module"] == m["id"]]
    counts[m["id"]] = (sum(1 for q in in_mod if q["id"] not in missing), len(in_mod))


def section_label(s: str) -> str:
    """Section list entry: a green tick when complete, else the module icon, plus answered / total."""
    if s == "profile":
        ok = ui.profile_done(profile)
        return (":green[:material/check_circle:]" if ok else ":material/apartment:") + " Organisation details" + \
            ("" if ok else " :red[· needed first]")
    a, n = counts[s]
    icon = ":green[:material/check_circle:]" if a == n else ui.MODULE_ICON[s]
    return f"{icon} {ui.MODULE_NAME[s]} :gray[{a}/{n}]"


def go(section: str) -> None:
    st.session_state[sec_key] = section


st.space("small")
nav, body = st.columns([1, 2.9], gap="large")
with nav:
    with st.container(border=True, key="card_nav", gap=None):
        st.html('<div class="nav-title">DIMENSIONS</div>')
        # One button per section, not a radio: the labels carry live answer counts, and a radio loses
        # its selection when an option's label changes (it then fell back to Organisation details).
        # The open section lives in plain session state, so answering can never move it.
        for s in sections:
            st.button(section_label(s), key=f"nav_{form}_{s}", on_click=go, args=(s,), type="tertiary",
                      width="stretch")
        st.html(f"<style>.st-key-nav_{form}_{section} button {{ background: #efeafd; }}"
                f".st-key-nav_{form}_{section} button p {{ color: #2a1f7a; font-weight: 600; }}</style>")

# Moving to another section starts at its top, not where the last one was scrolled to
# (unless the dashboard's "Update this answer" asked for one question: that one is scrolled to below)
focus = st.session_state.pop("focus_q", None)
if st.session_state.get(f"shown_{form}") not in (None, section) and not focus:
    ui.scroll_to_top()
st.session_state[f"shown_{form}"] = section

with body:
    if section == "profile" or not ui.profile_done(profile):
        if section != "profile":
            st.warning("Fill in your organisation details first. They decide which parameters apply to you.",
                       icon=":material/info:")
        with st.container(key="card_form_profile"), st.form("profile_form", border=False):
            ui.section_title(":material/apartment:", "Organisation details", "Step 1 of " + str(len(sections)),
                             "These decide which parameters apply to you. They are not scored.")
            values = {}
            fields = ui.PROFILE_FIELDS
            # row by row (not column by column), so the Tab key moves in reading order
            slots = [c for i in range(0, len(fields), 2) for c in st.columns(2)][:len(fields)]
            for slot, (k, label, opts) in zip(slots, fields):
                cur = profile.get(k)
                with slot:
                    if opts:
                        values[k] = st.selectbox(label, opts, index=opts.index(cur) if cur in opts else None,
                                                 placeholder="Choose")
                    else:
                        values[k] = st.number_input(label, min_value=0, max_value=10_000_000, step=1,
                                                    value=None if cur in (None, "") else int(cur),
                                                    placeholder="Enter a whole number")
            saved = st.form_submit_button("Save and continue", type="primary", icon=":material/arrow_forward:",
                                          icon_position="right")
        if saved:
            if any(v in (None, "") for v in values.values()):
                st.error("Please answer all five to continue.", icon=":material/error:")
            else:
                db.save_profile(user["id"], values)
                st.session_state.profile = values
                st.session_state[f"goto_{form}"] = modules[0]["id"]
                st.rerun()
        st.stop()

    idx = sections.index(section)
    a, n = counts[section]
    ui.section_title(ui.MODULE_ICON[section], ui.MODULE_NAME[section], f"{a} of {n} answered",
                     f"Dimension {idx} of {len(sections) - 1}")
    for q in [q for q in qs if q["module"] == section]:
        ui.question_card(form, q, result["results"][q["id"]], 0, todo and q["id"] in missing)
    if focus:
        ui.scroll_to(f"q_{form}_{focus}")

    prv = sections[idx - 1] if idx > 0 else None
    nxt = sections[idx + 1] if idx + 1 < len(sections) else None
    with st.container(border=True, key="card_stepper", horizontal=True, vertical_alignment="center",
                      horizontal_alignment="distribute"):
        if prv:
            st.button("Previous", icon=":material/arrow_back:", on_click=go, args=(prv,), key="prev_section")
        st.caption(submit_note(), width="stretch")
        if nxt:
            st.button(f"Next: {ui.MODULE_NAME[nxt]}", type="primary", icon=":material/arrow_forward:",
                      icon_position="right", on_click=go, args=(nxt,), key="next_section")
            if st.button("Submit", icon=":material/send:", key="submit_form"):
                submit()
        elif st.button("Submit and see score", type="primary", icon=":material/send:", key="submit_form"):
            submit()
