from html import escape

import streamlit as st

import auth
import db
import ui

user = ui.user()
ui.page_header("Account", user["name"], "Your contact details and password.")

st.html("""<style>
  .ac-row { display: flex; align-items: center; gap: 14px; padding: 12px 0; border-bottom: 1px solid #f2f0f9; }
  .ac-row:last-child { border-bottom: 0; }
  .ac-row i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 20px; color: #452fa3;
    width: 38px; height: 38px; border-radius: 12px; background: #efeafd; display: flex; align-items: center;
    justify-content: center; flex: none; }
  .ac-row span { display: block; font-size: .78rem; color: #6b6890; }
  .ac-row b { font-weight: 500; color: #1c1a3a; word-break: break-word; }
</style>""")

st.space("small")
left, right = st.columns(2, gap="large")
with left, st.container(border=True, key="card_account", height="stretch"):
    ui.section_title(":material/badge:", "Your details")
    rows = [("person", "Name", user["name"]), ("mail", "Email ID", user["email"]),
            ("call", "Phone", user["phone"]), ("apartment", "Organisation", user["org_name"])]
    st.html("".join(f'<div class="ac-row"><i>{icon}</i><div><span>{label}</span><b>{escape(value or "–")}</b></div></div>'
                    for icon, label, value in rows))
    st.caption("To change these details, contact the Asteya Services team.")

with right:
    with st.container(key="card_form_password"), st.form("password_form", clear_on_submit=True, border=False):
        ui.section_title(":material/lock_reset:", "Change password")
        current = st.text_input("Current password", type="password", autocomplete="current-password")
        new = st.text_input("New password", type="password", autocomplete="new-password",
                            placeholder="At least 8 characters")
        changed = st.form_submit_button("Change password", type="primary", icon=":material/check:")
    if changed:
        row = db.get_user(user["id"])
        if not row or not auth.verify_password(current, row["password_hash"]):
            st.error("The current password is not correct.", icon=":material/error:")
        elif len(new) < 8:
            st.error("Use at least 8 characters for the new password.", icon=":material/error:")
        else:
            db.update_password(user["id"], auth.hash_password(new))
            db.delete_other_sessions(user["id"], st.session_state.get("_session_token"))
            ui.forget_account_status()
            st.success("Password changed. Any other browser signed in to this account is now signed out.",
                       icon=":material/check_circle:")
