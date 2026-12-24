import re

import streamlit as st

import auth
import auth_ui
import db
import privacy
import ratelimit as RL
import ui

consent_text = privacy.account_consent(ui.OWNER)  # saved word for word with the consent record


def create_account() -> None:
    """Runs on "Create account" before the page is drawn: check every field, then create the user.
    Problems go to st.session_state.reg_errors ({widget key: message}) and show under each field."""
    v = {k: st.session_state.get(k) for k in ("reg_name", "reg_email", "reg_phone", "reg_org", "reg_password")}
    name = (v["reg_name"] or "").strip()
    email = (v["reg_email"] or "").strip().lower()
    phone = (v["reg_phone"] or "").strip()
    org = (v["reg_org"] or "").strip()
    password = v["reg_password"] or ""

    errors = {}
    if not name:
        errors["reg_name"] = "Enter your name."
    if not email:
        errors["reg_email"] = "Enter your email ID."
    elif not auth.valid_email(email):
        errors["reg_email"] = "Enter a full email ID, like name@organisation.org."
    if not phone:
        errors["reg_phone"] = "Enter your phone number."
    elif not re.fullmatch(r"[0-9+\-() ]{10,30}", phone) or len(re.sub(r"\D", "", phone)) < 10:
        errors["reg_phone"] = "Enter at least 10 digits (you may use +, -, spaces and brackets)."
    if not org:
        errors["reg_org"] = "Enter the registered full name of the organisation."
    problem = auth.password_problem(password, email, org)
    if problem:
        errors["reg_password"] = problem
    if not st.session_state.get("reg_consent"):
        errors["reg_consent"] = "Please tick this box to create your account."
    ip = ui.client_ip()
    # Checked and counted in one step (a taken email ID counts too: that stops bulk checks of who is registered)
    wait = RL.attempt(("register_ip", ip, RL.REGISTER_PER_IP)) if not errors else 0
    if wait:
        errors["reg_email"] = f"Too many new accounts from this network. Please try again in {RL.wait_text(wait)}."
    if not errors:
        try:
            uid = db.create_user(name, email, phone, org, auth.hash_password(password),
                                 consent=privacy.record(privacy.ACCOUNT, ui.OWNER, ui.CONTACT, consent_text, "register"))
        except db.EmailTaken:
            errors["reg_email"] = "This email ID is already registered. Use Sign in instead."
        else:
            ui.sign_in_as({"id": uid, "name": name, "email": email, "phone": phone,
                           "org_name": org, "role": "ngo"})
    st.session_state.reg_errors = errors


# Shown once after a "Create account" click; any other rerun clears them
errors = st.session_state.pop("reg_errors", {})

auth_ui.page_chrome()
auth_ui.top_link("app_pages/signin.py", "Sign in", ":material/login:")
auth_ui.mark_invalid(list(errors))

hero, form_col = st.columns([1.12, 1], gap="large", vertical_alignment="top")
with hero:
    auth_ui.hero()

with form_col, st.container(key="auth_card", gap="medium"):
    auth_ui.card_heading("Create your account", "Already have an account?", "app_pages/signin.py", "Sign in")
    with st.form("register", border=False):
        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Your name", max_chars=120, autocomplete="name", placeholder="Full name",
                          icon=":material/person:", key="reg_name")
            auth_ui.field_error(errors.get("reg_name"))
        with c2:
            st.text_input("Email ID", max_chars=190, autocomplete="email", placeholder="name@organisation.org",
                          icon=":material/mail:", key="reg_email")
            auth_ui.field_error(errors.get("reg_email"))
        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Phone", max_chars=30, autocomplete="tel", placeholder="10-digit mobile",
                          icon=":material/call:", key="reg_phone")
            auth_ui.field_error(errors.get("reg_phone"))
        with c2:
            st.text_input(ui.ORG_LABEL, max_chars=200, autocomplete="organization",
                          placeholder="As on the registration certificate", icon=":material/account_balance:",
                          key="reg_org")
            auth_ui.field_error(errors.get("reg_org"))
        st.text_input("Choose a password (at least 8 characters)", type="password", autocomplete="new-password",
                      max_chars=auth.MAX_PASSWORD,
                      placeholder="At least 8 characters", icon=":material/lock:", key="reg_password")
        auth_ui.field_error(errors.get("reg_password"))
        with st.expander("Privacy notice: what we collect, why, and your rights", icon=":material/policy:"):
            st.markdown(privacy.notice(ui.OWNER, ui.CONTACT))
        st.checkbox(ui.md(consent_text), key="reg_consent")
        auth_ui.field_error(errors.get("reg_consent"))
        auth_ui.error_summary(len(errors))
        st.form_submit_button("Create account", type="primary", width="stretch", on_click=create_account,
                              icon=":material/arrow_forward:", icon_position="right")
    auth_ui.privacy_note()

auth_ui.footer()
