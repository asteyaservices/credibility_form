import streamlit as st

import auth
import auth_ui
import db
import ratelimit as RL
import ui


def sign_in() -> None:
    """Runs on "Sign in" before the page is drawn. Problems go to st.session_state.signin_errors."""
    email = (st.session_state.get("si_email") or "").strip().lower()
    password = st.session_state.get("si_password") or ""
    errors = {}
    if not email:
        errors["si_email"] = "Enter your email ID."
    if not password:
        errors["si_password"] = "Enter your password."
    ip = ui.client_ip()
    wait = max(RL.blocked_for("signin_email", email, RL.SIGNIN_PER_EMAIL),
               RL.blocked_for("signin_ip", ip, RL.SIGNIN_PER_IP)) if email else 0
    if not errors and wait:
        # Too many wrong passwords: stop guessing, whatever the password now is
        errors["si_password"] = f"Too many attempts. Please wait {RL.wait_text(wait)} and try again."
    elif not errors:
        row = db.get_user_by_email(email)
        if auth.verify_or_dummy(password, row["password_hash"] if row else None):
            RL.clear("signin_email", email)
            if not row.get("active", 1):
                errors["si_password"] = f"This account is turned off. Write to {ui.CONTACT}."
            else:
                ui.sign_in_as(row)
                try:
                    db.mark_login(row["id"])
                except Exception:  # noqa: BLE001 - the last sign-in time is only shown to admins
                    pass
        else:
            RL.hit("signin_email", email)
            RL.hit("signin_ip", ip)
            # Same message either way, so the page does not reveal which email IDs are registered
            errors["si_email"] = ""
            errors["si_password"] = "The email ID or password is not correct."
    st.session_state.signin_errors = errors


errors = st.session_state.pop("signin_errors", {})

auth_ui.page_chrome()
auth_ui.top_link("app_pages/register.py", "Create account", ":material/person_add:")
auth_ui.mark_invalid(list(errors))

hero, form_col = st.columns([1.12, 1], gap="large", vertical_alignment="top")
with hero:
    auth_ui.hero()

with form_col, st.container(key="auth_card", gap="medium"):
    auth_ui.card_heading("Welcome back", "New here?", "app_pages/register.py", "Create an account")
    note = st.session_state.pop("signed_out_note", None)
    if note:
        st.warning(note, icon=":material/info:")
    with st.form("signin", border=False):
        st.text_input("Email ID", autocomplete="email", placeholder="name@organisation.org",
                      icon=":material/mail:", key="si_email")
        auth_ui.field_error(errors.get("si_email"))
        st.text_input("Password", type="password", autocomplete="current-password", max_chars=auth.MAX_PASSWORD,
                      placeholder="Your password", icon=":material/lock:", key="si_password")
        auth_ui.field_error(errors.get("si_password"))
        st.form_submit_button("Sign in", type="primary", width="stretch", on_click=sign_in,
                              icon=":material/arrow_forward:", icon_position="right")

    st.caption(f"Forgot your password? Write to {ui.CONTACT} for a new one.", text_alignment="center")
    auth_ui.privacy_note()
    st.page_link("app_pages/privacy.py", label="Privacy notice", icon=":material/policy:")

auth_ui.footer()
