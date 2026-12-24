"""Expert-Guided Assessment, as in the v1.8 preview.

No request (or the last one closed): what you get, and a form to submit interest with a preferred call slot.
Interest sent: what happens next. Accepted: open the assessment (Detailed diagnostic answers carried over,
with a document upload for each parameter) and download Asteya's reports.
"""

import hashlib
import hmac
import os
import secrets
import time
from datetime import date

import streamlit as st

import db
import guided
import mailer
import privacy
import ratelimit as RL
import ui

user = ui.user()
st.session_state.pop("admin_view", None)
a = ui.assist()
status = a["status"] if a else None
today = date.fromisoformat(ui.today())
AGREE = privacy.expert_consent(ui.OWNER)  # saved word for word with the consent record

ui.page_header("", guided.NAME, guided.LEAD)


def day_text(d) -> str:
    return guided.show(d if isinstance(d, date) else d.date())


def steps() -> None:
    with st.container(border=True, key="card_guided_steps"):
        ui.section_title(":material/checklist:", "What you get")
        st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(guided.STEPS, 1)))


def reports(intro: str = "") -> None:
    with st.container(border=True, key="card_guided_reports", height="stretch"):
        ui.section_title(":material/folder_shared:", "Reports from Asteya")
        if intro:
            st.write(intro)
        docs = db.documents(user["id"], "report")
        if not docs:
            st.caption("Your gap analysis and one-year plan will appear here when Asteya adds them.")
        for d in docs:
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                st.download_button(f"{d['ref']}: {ui.md(d['name'])}", lambda i=d["id"]: ui.doc_bytes(i, user["id"]),
                                   file_name=d["name"], icon=":material/download:", type="tertiary",
                                   on_click="ignore", key=f"rep_{d['id']}")
                st.caption(f"{guided.size_text(d['size'])} · {day_text(d['created_at'])}", width="content")


# ---------- Interest sent: waiting for Asteya ----------
if status == "interested":
    steps()
    st.stop()

# ---------- Accepted: the assessment and the reports ----------
if status == "accepted":
    left, right = st.columns(2, gap="medium")
    with left, st.container(border=True, key="card_guided_open", height="stretch"):
        ui.section_title(":material/upload_file:", "Assessment and documents")
        st.write("Your answers from the Detailed diagnostic are carried over. Check them and upload the document "
                 "for each parameter.")
        if st.button("Open assessment", type="primary", icon=":material/arrow_forward:", icon_position="right",
                     key="guided_open"):
            st.session_state.form_choice = st.session_state.form_pick = "guided"
            st.switch_page("app_pages/assessment.py")
    with right:
        reports()
    st.stop()

# ---------- No request, or the last one is closed: submit interest ----------
if status == "closed":
    reports("Your earlier engagement is closed. Submit interest again to start a new one.")


def email_confirmation(by: str, day, slot) -> None:
    """Thank-you email to the NGO, with the Asteya team in CC (NOTIFY_EMAIL). Sent in the background;
    nothing is sent when SMTP is not set up in .env."""
    phone = by == "Phone"
    subject, text, html = mailer.expert_interest_thanks(user["name"], user["org_name"], by,
                                                        guided.show(day) if phone and day else None,
                                                        slot if phone else None, ui.OWNER, ui.CONTACT,
                                                        "https://asteyaservices.com/")
    mailer.send(user["email"], subject, text, html, reply_to=ui.CONTACT,
                cc=mailer.cc_list(os.getenv("NOTIFY_EMAIL")))


# ---------- Email ID check before Asteya sends any email to this address ----------
# Registration does not prove the person owns the email ID. Without this check, anyone could register with
# someone else's address and make Asteya's mail server send it an email carrying their own name and text.
CODE_MINUTES, CODE_TRIES = 15, 5


def needs_email_check() -> bool:
    return mailer.configured() and not db.email_verified(user["id"])  # no mail set up: nothing is sent anyway


def _code_hash(code: str) -> str:
    return hashlib.sha256(f"{user['id']}:{code}".encode()).hexdigest()


def send_code() -> None:
    wait = RL.attempt(("email_code", f"user:{user['id']}", RL.EMAIL_CODE_PER_USER))
    if wait:
        st.session_state.ev_msg = f"error:Too many codes asked for. Please wait {RL.wait_text(wait)}."
        return
    code = f"{secrets.randbelow(10**6):06d}"
    st.session_state.ev_code = (_code_hash(code), time.monotonic() + CODE_MINUTES * 60, 0)
    subject, text, html = mailer.email_code(code, ui.OWNER, CODE_MINUTES)
    mailer.send(user["email"], subject, text, html)  # to the account's own address only, no CC
    st.session_state.ev_msg = f"We sent a 6-digit code to {user['email']}. It works for {CODE_MINUTES} minutes."


def check_code() -> None:
    held = st.session_state.get("ev_code")
    typed = (st.session_state.get("ev_typed") or "").strip()
    if not held or time.monotonic() > held[1]:
        st.session_state.ev_msg = "error:The code has expired. Ask for a new one."
        st.session_state.pop("ev_code", None)
        return
    if hmac.compare_digest(held[0], _code_hash(typed)):
        db.mark_email_verified(user["id"])
        st.session_state.pop("ev_code", None)
        st.session_state.ev_msg = "Email ID confirmed."
        return
    tries = held[2] + 1
    if tries >= CODE_TRIES:
        st.session_state.pop("ev_code", None)
        st.session_state.ev_msg = "error:Too many wrong codes. Ask for a new one."
    else:
        st.session_state.ev_code = (held[0], held[1], tries)
        st.session_state.ev_msg = "error:That code is not right. Check the email and try again."


def email_check_card() -> None:
    ui.section_title(":material/mark_email_read:", "Confirm your email ID")
    st.write(f"Before Asteya writes to you, confirm that {ui.md(user['email'])} is yours. We will email you a "
             "6-digit code.")
    msg = st.session_state.pop("ev_msg", None)
    if msg:
        (st.error(msg[6:], icon=":material/error:") if msg.startswith("error:")
         else st.success(msg, icon=":material/check_circle:"))
    if st.session_state.get("ev_code"):
        with st.form("ev_form", border=False):
            st.text_input("Code from the email", max_chars=6, key="ev_typed", placeholder="6 digits")
            st.form_submit_button("Confirm", type="primary", on_click=check_code)
        st.button("Send a new code", key="ev_resend", type="tertiary", on_click=send_code)
    else:
        st.button("Email me a code", key="ev_send", type="primary", icon=":material/send:", on_click=send_code)


def send() -> None:
    """Check the form, then save the request. Problems go to st.session_state.gi_error."""
    if needs_email_check():  # also checked here, not only by hiding the form
        st.session_state.gi_error = "Confirm your email ID first."
        return
    by = st.session_state.get("gi_by", "Phone")
    day, slot = st.session_state.get("gi_date"), st.session_state.get("gi_slot")
    problem = None
    if by == "Phone":
        problem = guided.check_slot(day, slot, today)
        if not problem and slot in db.slots_taken(day):
            problem = "This slot was just taken. Please choose another."
    if not problem and not st.session_state.get("gi_agree"):
        problem = "Tick the box to continue."
    if not problem:  # many accounts from one address cannot book every call slot
        wait = RL.attempt(("guided_ip", ui.client_ip(), RL.GUIDED_PER_IP))
        if wait:
            problem = f"Too many requests from this network today. Please try again in {RL.wait_text(wait)}."
    if not problem:
        try:
            db.assist_create(user["id"], by, day, slot, (st.session_state.get("gi_note") or "").strip(),
                             consent=privacy.record(privacy.EXPERT_GUIDED, ui.OWNER, ui.CONTACT, AGREE,
                                                    "expert_interest"))
        except db.SlotTaken:
            problem = "This slot was just taken. Please choose another."
        except db.RequestOpen:
            problem = "You already have an open request."
        else:
            ui.forget_assist()
            email_confirmation(by, day, slot)
    st.session_state.gi_error = problem


left, right = st.columns([1, 1.25], gap="medium")
with left:
    steps()
with right, st.container(border=True, key="card_guided_interest"):
    if needs_email_check():
        email_check_card()
        st.stop()
    if st.session_state.pop("ev_msg", None) == "Email ID confirmed.":  # just confirmed: say so once
        st.success("Email ID confirmed. You can now submit your interest.", icon=":material/check_circle:")
    ui.section_title(":material/support_agent:", "Submit your interest")
    st.caption(f"We will contact {ui.md(user['name'])} at {ui.md(user['phone'])} or {ui.md(user['email'])}.")
    by = st.selectbox("Contact me by", ["Phone", "Email"], key="gi_by",
                      format_func={"Phone": "Phone call", "Email": "Email"}.get)
    if by == "Phone":
        first, last = guided.slot_range(today)
        c1, c2 = st.columns(2)
        with c1:
            day = st.date_input("Preferred date", value=None, min_value=first, max_value=last, format="DD/MM/YYYY",
                                key="gi_date")
        taken = set(db.slots_taken(day)) if day else set()
        with c2:
            st.selectbox("Time slot (1 hour)", guided.SLOTS, index=None, placeholder="Choose", key="gi_slot",
                         format_func=lambda s: f"{s} (taken)" if s in taken else s)
        st.caption("Monday to Friday, 10 am to 5 pm, except 1 to 2 pm. Asteya will confirm the time.")
        if day and len(taken) == len(guided.SLOTS):
            st.warning("All slots on this date are taken. Please choose another date.", icon=":material/event_busy:")
    st.text_area("What do you need help with? (optional)", max_chars=1000, key="gi_note")
    st.checkbox(ui.md(AGREE), key="gi_agree")
    st.page_link("app_pages/privacy.py", label="Privacy notice", icon=":material/policy:")
    error = st.session_state.pop("gi_error", None)
    if error:
        st.error(error, icon=":material/error:")
    st.button("Submit interest", type="primary", icon=":material/send:", on_click=send, key="gi_send")
