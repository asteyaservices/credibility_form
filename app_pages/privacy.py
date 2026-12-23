"""Privacy notice: open to everyone, signed in or not (linked from Register, Sign in, Account and Expert-Guided)."""

import streamlit as st

import auth_ui
import privacy
import ui

user = st.session_state.get("user")
if user:
    ui.page_header("Privacy", "Privacy notice", f"How {ui.OWNER} uses your personal data, and your rights.")
    with st.container(border=True, key="card_privacy"):
        st.markdown(privacy.notice(ui.OWNER, ui.CONTACT))
else:
    auth_ui.page_chrome()
    auth_ui.top_link("app_pages/signin.py", "Sign in", ":material/login:")
    with st.container(key="auth_card", gap="medium"):
        st.markdown(f"## Privacy notice\n\nHow {ui.md(ui.OWNER)} uses your personal data, and your rights.")
        st.markdown(privacy.notice(ui.OWNER, ui.CONTACT))
        st.page_link("app_pages/register.py", label="Back to Register", icon=":material/arrow_back:")
    auth_ui.footer()
