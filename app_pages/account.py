from html import escape

import streamlit as st

import auth
import db
import privacy
import ratelimit as RL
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
            ("call", "Phone", user["phone"]), ("apartment", ui.ORG_LABEL, user["org_name"])]
    st.html("".join(f'<div class="ac-row"><i>{icon}</i><div><span>{label}</span><b>{escape(value or "–")}</b></div></div>'
                    for icon, label, value in rows))
    st.caption(f"To change these details, write to {ui.CONTACT}.")

with right:
    with st.container(key="card_form_password"), st.form("password_form", clear_on_submit=True, border=False):
        ui.section_title(":material/lock_reset:", "Change password")
        current = st.text_input("Current password", type="password", autocomplete="current-password",
                                max_chars=auth.MAX_PASSWORD)
        new = st.text_input("New password (at least 8 characters)", type="password", autocomplete="new-password",
                            max_chars=auth.MAX_PASSWORD)
        changed = st.form_submit_button("Change password", type="primary", icon=":material/check:")
    if changed:
        row = db.get_user(user["id"])
        wait = RL.blocked_for("signin_email", user["email"], RL.SIGNIN_PER_EMAIL)
        if wait:
            st.error(f"Too many attempts. Please wait {RL.wait_text(wait)} and try again.", icon=":material/error:")
        elif not row or not auth.verify_password(current, row["password_hash"]):
            RL.hit("signin_email", user["email"])
            st.error("The current password is not correct.", icon=":material/error:")
        elif auth.password_problem(new, user["email"], user["org_name"]):
            st.error(auth.password_problem(new, user["email"], user["org_name"]), icon=":material/error:")
        else:
            db.update_password(user["id"], auth.hash_password(new))
            db.delete_other_sessions(user["id"], st.session_state.get("_session_token"))
            ui.forget_account_status()
            st.success("Password changed. Any other browser signed in to this account is now signed out.",
                       icon=":material/check_circle:")

# ---------- Privacy and consent (DPDP Act): what was agreed to, and how to use your rights ----------
PURPOSE = {privacy.ACCOUNT: "Your account and assessments", privacy.EXPERT_GUIDED: "Expert-Guided Assessment"}
st.space("small")
with st.container(border=True, key="card_account_privacy"):
    ui.section_title(":material/policy:", "Privacy and consent")
    records = db.consents(user["id"])
    if records:
        st.markdown("\n".join(
            f"- **{PURPOSE.get(c['purpose'], c['purpose'])}**: consent "
            f"{'given' if c['action'] == 'given' else 'withdrawn'} on {c['created_at']:%d %b %Y}"
            + ("" if c["notice_version"] == "before-records" else f" (privacy notice of {c['notice_version']})")
            for c in records))
    else:
        st.caption("No consent record found.")
    st.write(f"To get a summary of your data, correct it, nominate someone, raise a grievance, or **withdraw your "
             f"consent**, write to {ui.CONTACT} from your registered email ID. Withdrawing consent erases your "
             "account, answers, results and uploaded documents.")
    st.page_link("app_pages/privacy.py", label="Read the privacy notice", icon=":material/arrow_forward:")
