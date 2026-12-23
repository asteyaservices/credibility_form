"""Shown instead of the app after an admin reset the password: the user chooses their own to continue."""

import streamlit as st

import auth
import db
import ui

user = ui.user()
ui.page_header("Account", "Choose a new password",
               "An admin gave you a temporary password. Choose your own to continue. Only you will know it.")
st.space("small")

_, mid, _ = st.columns([1, 2, 1])
with mid:
    with st.container(key="card_form_new_password"), st.form("new_password_form", border=False):
        ui.section_title(":material/lock_reset:", "New password")
        new = st.text_input("New password", type="password", autocomplete="new-password",
                            placeholder="At least 8 characters", max_chars=auth.MAX_PASSWORD)
        again = st.text_input("Type it again", type="password", autocomplete="new-password",
                              max_chars=auth.MAX_PASSWORD)
        saved = st.form_submit_button("Save and continue", type="primary", icon=":material/arrow_forward:",
                                      icon_position="right", width="stretch")
    if saved:
        row = db.get_user(user["id"])
        problem = auth.password_problem(new, user["email"], user["org_name"])
        if problem:
            st.error(problem, icon=":material/error:")
        elif new != again:
            st.error("The two passwords are not the same.", icon=":material/error:")
        elif row and auth.verify_password(new, row["password_hash"]):
            st.error("Choose a password that is different from the temporary one.", icon=":material/error:")
        else:
            db.update_password(user["id"], auth.hash_password(new))
            db.delete_other_sessions(user["id"], st.session_state.get("_session_token"))
            ui.forget_account_status()
            st.session_state.user = {**user, "must_change_password": False}
            st.rerun()
    st.button("Sign out", icon=":material/logout:", type="tertiary", on_click=ui.sign_out, key="np_sign_out")
