import unicodedata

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
    if not errors:
        row = db.get_user_by_email(email)
        # Limit the account itself, not the spelling typed: MySQL matches 'ásha@' and full-width letters to
        # the same row, and each spelling would otherwise get 5 fresh guesses
        who = f"user:{row['id']}" if row else unicodedata.normalize("NFKC", email).casefold()
        # 5 tries per account from this address (so a stranger elsewhere cannot lock the owner out), 50 per
        # account in all. Without a known address (no TRUST_PROXY), 5 per account, as before.
        here = f"{who}|{ip}" if ip else who
        # Check and count in one step, so many tabs pressing Sign in at once cannot all get past the check
        wait = RL.attempt(("signin_email", here, RL.SIGNIN_PER_EMAIL), ("signin_account", who, RL.SIGNIN_PER_ACCOUNT),
                          ("signin_ip", ip, RL.SIGNIN_PER_IP))
        if wait:
            # Too many wrong passwords: stop guessing, whatever the password now is
            errors["si_password"] = f"Too many attempts. Please wait {RL.wait_text(wait)} and try again."
        elif auth.verify_or_dummy(password, row["password_hash"] if row else None):
            RL.clear("signin_email", here)
            RL.release("signin_account", who)
            RL.release("signin_ip", ip)  # the account and address limits count failed sign-ins only
            if not row.get("active", 1):
                errors["si_password"] = f"This account is turned off. Write to {ui.CONTACT}."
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
        st.text_input("Password", type="password", autocomplete="current-password", max_chars=auth.MAX_PASSWORD,
                      placeholder="Your password", icon=":material/lock:", key="si_password")
        auth_ui.field_error(errors.get("si_password"))
        st.form_submit_button("Sign in", type="primary", width="stretch", on_click=sign_in,
                              icon=":material/arrow_forward:", icon_position="right")

    st.caption(f"Forgot your password? Write to {ui.CONTACT} for a new one.", text_alignment="center")
    auth_ui.privacy_note()
    st.page_link("app_pages/privacy.py", label="Privacy notice", icon=":material/policy:")

auth_ui.footer()
