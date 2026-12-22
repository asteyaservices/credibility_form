import streamlit as st

import db
import ui

user = ui.user()
started = db.forms_started(user["id"])
latest = {}
for s in db.user_submissions(user["id"]):  # newest first
    latest.setdefault(s["form"], s)

with st.container(key="welcome", horizontal=True, vertical_alignment="center", gap="medium"):
    st.image(ui.LOTUS, width=56)
    with st.container(gap=None):
        st.markdown(f":violet[**WELCOME, {user['name'].split()[0].upper()}**]")
        st.title(user["org_name"])
        st.markdown(":gray[Choose a form. Your answers save as you go, so you can stop and come back.]")

st.space("small")
cols = st.columns(3, gap="medium")
for col, (key, meta) in zip(cols, ui.FORMS.items()):
    sub = latest.get(key)
    with col, st.container(border=True, key=f"card_home_{key}", height="stretch", gap="medium"):
        with st.container(horizontal=True, vertical_alignment="center"):
            ui.icon_tile(f"home_{key}", ui.FORM_ICON[key])
            st.space("stretch")
            if sub:
                st.badge("Submitted", icon=":material/check_circle:", color="green")
            elif key in started:
                st.badge("In progress", icon=":material/pending:", color="orange")
            else:
                st.badge("Not started", color="gray")
        st.subheader(meta["name"])
        st.caption(f"{ui.FORM_SIZE[key]} · {meta['about']}")
        st.space("stretch")
        if sub:
            label, color, _ = ui.BAND[sub["band"]]
            with st.container(horizontal=True, vertical_alignment="bottom", gap="small"):
                st.markdown(f"## {float(sub['overall']):g}%")
                st.badge(label, color=color)
            st.caption(f"Last submitted {sub['submitted_at']:%d %b %Y}")
        with st.container(horizontal=True):
            action = "Update answers" if sub else "Continue" if key in started else "Start"
            if st.button(action, key=f"go_{key}", type="primary", icon=":material/arrow_forward:",
                         icon_position="right", width="stretch"):
                st.session_state.form_choice = key
                st.switch_page("app_pages/assessment.py")
            if sub and st.button("See result", key=f"see_{key}", icon=":material/insights:", width="stretch"):
                st.session_state.form_choice = key
                st.switch_page("app_pages/result.py")
