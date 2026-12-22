import os

import streamlit as st

import auth
import auth_ui
import db

auth_ui.page_chrome()
hero, form_col = st.columns([1.12, 1], gap="large", vertical_alignment="center")
with hero:
    auth_ui.hero()

with form_col, st.container(key="auth_card", gap="medium"):
    auth_ui.card_heading("Welcome back", "Sign in to continue your forms or see your score")
    with st.form("signin", border=False):
        email = st.text_input("Email ID", autocomplete="email", placeholder="name@organisation.org",
                              icon=":material/mail:")
        password = st.text_input("Password", type="password", autocomplete="current-password",
                                 placeholder="Your password", icon=":material/lock:")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch",
                                          icon=":material/arrow_forward:", icon_position="right")

    if submitted:
        row = db.get_user_by_email(email.strip().lower())
        if row and auth.verify_password(password, row["password_hash"]):
            st.session_state.user = {k: row[k] for k in ("id", "name", "email", "phone", "org_name", "role")}
            st.rerun()
        else:
            st.error("The email ID or password is not correct.", icon=":material/error:")

    contact = os.getenv("CONTACT_EMAIL")
    st.caption(f"Forgot your password? Write to {contact} for a new one." if contact
               else "Forgot your password? Contact the Asteya Services team.", text_alignment="center")
    with st.container(key="auth_switch", horizontal=True, horizontal_alignment="center",
                      vertical_alignment="center", gap="small"):
        st.caption("New here?", width="content")
        st.page_link("app_pages/register.py", label="Create an account", icon=":material/arrow_forward:",
                     icon_position="right")
    auth_ui.privacy_note()

auth_ui.footer()
