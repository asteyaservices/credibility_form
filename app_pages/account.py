import streamlit as st

import auth
import db
import ui

user = ui.user()
st.title("Account")

left, right = st.columns(2, gap="large")
with left:
    with st.container(border=True, key="card_account"):
        st.subheader("Your details")
        for label, value in [("Name", user["name"]), ("Email ID", user["email"]),
                             ("Phone", user["phone"]), ("Organisation", user["org_name"])]:
            st.caption(label)
            st.text(value)

with right:
    with st.container(key="card_form_password"), st.form("password_form", clear_on_submit=True):
        st.subheader("Change password")
        current = st.text_input("Current password", type="password", autocomplete="current-password")
        new = st.text_input("New password (at least 8 characters)", type="password", autocomplete="new-password")
        changed = st.form_submit_button("Change password", type="primary")
    if changed:
        row = db.get_user(user["id"])
        if not row or not auth.verify_password(current, row["password_hash"]):
            st.error("The current password is not correct.")
        elif len(new) < 8:
            st.error("Use at least 8 characters for the new password.")
        else:
            db.update_password(user["id"], auth.hash_password(new))
            st.success("Password changed.")
