import os

import streamlit as st

import auth
import auth_ui
import db

owner = os.getenv("ASSESSMENT_OWNER") or "Asteya Services"
contact = os.getenv("CONTACT_EMAIL")
consent_text = (f"I agree that :blue[{owner}] may store the details and answers I enter, use them to prepare my "
                "assessment, and contact me about it.")
if contact:
    consent_text += f" To see, correct or delete my data, I can write to {contact}."

auth_ui.page_chrome()
hero, form_col = st.columns([1.12, 1], gap="large", vertical_alignment="center")
with hero:
    auth_ui.hero()

with form_col, st.container(key="auth_card", gap="medium"):
    auth_ui.card_heading("Create your account", "Get started in seconds")
    with st.form("register", border=False):
        c1, c2 = st.columns(2)
        name = c1.text_input("Your name", max_chars=120, autocomplete="name", placeholder="Full name",
                             icon=":material/person:")
        email = c2.text_input("Email ID", max_chars=190, autocomplete="email", placeholder="name@organisation.org",
                              icon=":material/mail:")
        c1, c2 = st.columns(2)
        phone = c1.text_input("Phone", max_chars=30, autocomplete="tel", placeholder="10-digit mobile",
                              icon=":material/call:")
        org = c2.text_input("Organisation name", max_chars=200, autocomplete="organization",
                            placeholder="Registered name", icon=":material/account_balance:")
        password = st.text_input("Password", type="password", autocomplete="new-password",
                                 placeholder="At least 8 characters", icon=":material/lock:")
        consent = st.checkbox(consent_text)
        submitted = st.form_submit_button("Create account", type="primary", width="stretch",
                                          icon=":material/arrow_forward:", icon_position="right")

    if submitted:
        name, email, phone, org = name.strip(), email.strip().lower(), phone.strip(), org.strip()
        errors = []
        if not (name and phone and org):
            errors.append("Fill in your name, phone and organisation name.")
        if not auth.valid_email(email):
            errors.append("Enter a full email ID.")
        if len(password) < 8:
            errors.append("Use at least 8 characters for the password.")
        if not consent:
            errors.append("Tick the consent box to continue.")
        if errors:
            st.error(" ".join(errors), title="Please check your details", icon=":material/error:")
        else:
            try:
                uid = db.create_user(name, email, phone, org, auth.hash_password(password))
            except db.EmailTaken:
                st.error("This email ID is already registered. Sign in instead.", icon=":material/error:")
            else:
                st.session_state.user = {"id": uid, "name": name, "email": email, "phone": phone,
                                         "org_name": org, "role": "ngo"}
                st.rerun()

    with st.container(key="auth_switch", horizontal=True, horizontal_alignment="center",
                      vertical_alignment="center", gap="small"):
        st.caption("Already have an account?", width="content")
        st.page_link("app_pages/signin.py", label="Sign in", icon=":material/arrow_forward:", icon_position="right")
    auth_ui.privacy_note()

auth_ui.footer()
