import os

import streamlit as st

import auth
import auth_ui
import db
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
    if not errors:
        row = db.get_user_by_email(email)
        if row and auth.verify_password(password, row["password_hash"]):
            if not row.get("active", 1):
                errors["si_password"] = "This account is turned off. Contact the Asteya Services team."
            else:
                ui.sign_in_as(row)
                try:
                    db.mark_login(row["id"])
                except Exception:  # noqa: BLE001 - the last sign-in time is only shown to admins
                    pass
        else:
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
        st.text_input("Password", type="password", autocomplete="current-password",
                      placeholder="Your password", icon=":material/lock:", key="si_password")
        auth_ui.field_error(errors.get("si_password"))
        st.form_submit_button("Sign in", type="primary", width="stretch", on_click=sign_in,
                              icon=":material/arrow_forward:", icon_position="right")

    contact = os.getenv("CONTACT_EMAIL")
    st.caption(f"Forgot your password? Write to {contact}: an admin will give you a temporary one." if contact
               else "Forgot your password? Contact the Asteya Services team: an admin will give you a temporary one.",
               text_alignment="center")
    auth_ui.privacy_note()

auth_ui.footer()
