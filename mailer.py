"""Email through your SMTP server (settings in .env). No Streamlit here.

Sent in a background thread so a slow or failing mail server never holds up the page; a failure is
logged and the request is still saved. Nothing is sent when SMTP_HOST is not set.

.env settings:
    SMTP_HOST, SMTP_PORT (587 for STARTTLS, 465 for SSL), SMTP_USER, SMTP_PASSWORD,
    SMTP_SECURITY (starttls | ssl | none; default starttls), SMTP_FROM (default SMTP_USER),
    NOTIFY_EMAIL (optional: Asteya address(es), comma-separated, copied (CC) on each Expert-Guided
    thank-you email, so the team knows about the new request).
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html import escape

log = logging.getLogger(__name__)


def configured() -> bool:
    return bool(os.getenv("SMTP_HOST"))


def _send_now(msg: EmailMessage) -> None:
    host, security = os.getenv("SMTP_HOST"), (os.getenv("SMTP_SECURITY") or "starttls").lower()
    port = int(os.getenv("SMTP_PORT") or (465 if security == "ssl" else 587))
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD") or ""
    context = ssl.create_default_context()  # checks the server's certificate
    if security == "ssl":
        server = smtplib.SMTP_SSL(host, port, context=context, timeout=20)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    with server:
        if security == "starttls":
            server.starttls(context=context)
        if user:
            server.login(user, password)
        server.send_message(msg)


def cc_list(value: str | None) -> list[str]:
    """'a@x.org, b@x.org' -> ['a@x.org', 'b@x.org']."""
    return [a.strip() for a in (value or "").replace(";", ",").split(",") if a.strip()]


def send(to: str, subject: str, text: str, html: str | None = None, reply_to: str | None = None,
         wait: bool = False, cc: list[str] | None = None) -> bool:
    """Queue one email (plain text, with an HTML version if given). Returns False if mail is not set up.
    wait=True sends in this thread and raises on failure (for a test from the command line)."""
    if not configured() or not to:
        log.info("Mail not sent (SMTP_HOST not set): %s", subject)
        return False
    sender = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER") or ""
    msg = EmailMessage()
    msg["From"] = formataddr((os.getenv("ASSESSMENT_OWNER") or "Asteya Services", sender))
    msg["To"] = to
    if cc:
        msg["Cc"] = ", ".join(cc)  # send_message delivers to To and Cc
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    if wait:
        _send_now(msg)
        return True

    def work() -> None:
        try:
            _send_now(msg)
        except Exception:  # noqa: BLE001 - never break the app over an email
            log.exception("Could not send email %r", subject)

    threading.Thread(target=work, name="mail", daemon=True).start()
    return True


# ---------- Email ID check ----------

def email_code(code: str, owner: str, minutes: int) -> tuple[str, str, str]:
    """Subject, plain text and HTML of the code that proves the person owns their email ID. Fixed wording
    only: nothing a visitor typed goes into this email, so it cannot carry someone else's message."""
    subject = f"Your confirmation code: {code} | {owner}"
    text = (f"Your code to confirm this email ID for the NGO Credibility Assessment is {code}.\n\n"
            f"It works for {minutes} minutes. If you did not ask for it, ignore this email: nothing happens "
            f"without the code.\n\nTeam {owner}\n")
    e = escape
    html = (f'<!DOCTYPE html><html><body style="font-family:Arial,Helvetica,sans-serif;color:#1d1836">'
            f'<p>Your code to confirm this email ID for the NGO Credibility Assessment is</p>'
            f'<p style="font-size:28px;font-weight:bold;letter-spacing:6px;color:#3b2a9b">{e(code)}</p>'
            f'<p>It works for {minutes} minutes. If you did not ask for it, ignore this email: nothing happens '
            f'without the code.</p><p>Team {e(owner)}</p></body></html>')
    return subject, text, html


# ---------- Expert-Guided Assessment ----------

def _call_line(contact_by: str, day_text: str | None, slot: str | None) -> str:
    if contact_by == "Phone" and day_text:
        return f"A phone call on {day_text}, {slot}"
    return "By email"


def expert_interest_thanks(name: str, org: str, contact_by: str, day_text: str | None, slot: str | None,
                           owner: str, contact: str, website: str) -> tuple[str, str, str]:
    """Subject, plain text and HTML of the email to the NGO after it submits interest."""
    first = (name.split() or ["there"])[0]
    call = _call_line(contact_by, day_text, slot)
    subject = f"Thank you for your interest in the Expert-Guided Assessment | {owner}"
    text = f"""Dear {first},

Greetings from {owner}!

Thank you for registering your interest in the Expert-Guided Assessment for {org}. We have received your request.

Your preferred first contact: {call}.

What happens next
1. Our team will contact you to understand your needs and share the scope and fee. Submitting interest does not commit you to anything.
2. Once you agree, we open the Expert-Guided Assessment in your account. Your Detailed diagnostic answers are carried over, and you can upload a document for each parameter.
3. Our expert checks your documents and prepares a gap analysis and a one-year plan, then works with you through the year to close the gaps.

If you need to change the time or have a question, just reply to this email or write to {contact}.

Warm regards,
Team {owner}
{website}

You received this email because you submitted interest in the Expert-Guided Assessment. Our privacy notice is in the app.
"""
    e = escape
    steps = "".join(f"<li style='margin:0 0 8px'>{e(s)}</li>" for s in (
        "Our team will contact you to understand your needs and share the scope and fee. "
        "Submitting interest does not commit you to anything.",
        "Once you agree, we open the Expert-Guided Assessment in your account. Your Detailed diagnostic answers "
        "are carried over, and you can upload a document for each parameter.",
        "Our expert checks your documents and prepares a gap analysis and a one-year plan, then works with you "
        "through the year to close the gaps."))
    html = f"""<!DOCTYPE html><html><body style="margin:0;background:#f7f6fb;font-family:Arial,Helvetica,sans-serif;color:#1d1836">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f7f6fb;padding:24px 0">
<tr><td align="center">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border:1px solid #e6e2f3;border-radius:14px;overflow:hidden">
  <tr><td style="background:#1c1a3a;padding:20px 28px">
    <div style="color:#ffffff;font-size:20px;font-weight:bold">{e(owner)}</div>
    <div style="color:#e9a8d4;font-size:11px;letter-spacing:2px;margin-top:4px">NGO CREDIBILITY ASSESSMENT</div>
  </td></tr>
  <tr><td style="padding:28px">
    <p style="margin:0 0 14px;font-size:15px">Dear {e(first)},</p>
    <p style="margin:0 0 14px;font-size:15px">Greetings from <b>{e(owner)}</b>!</p>
    <p style="margin:0 0 18px;font-size:15px;line-height:1.55">Thank you for registering your interest in the
      <b>Expert-Guided Assessment</b> for <b>{e(org)}</b>. We have received your request.</p>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3effd;border-radius:10px">
      <tr><td style="padding:14px 18px;font-size:14px"><span style="color:#5b5775">Your preferred first contact</span><br>
        <b style="color:#3b2a9b">{e(call)}</b></td></tr></table>
    <h3 style="margin:24px 0 10px;font-size:16px;color:#1c1a3a">What happens next</h3>
    <ol style="margin:0;padding-left:20px;font-size:14px;line-height:1.55;color:#3a3655">{steps}</ol>
    <p style="margin:20px 0 0;font-size:14px;line-height:1.55">If you need to change the time or have a question,
      just reply to this email or write to <a href="mailto:{e(contact)}" style="color:#3b2a9b">{e(contact)}</a>.</p>
    <p style="margin:22px 0 0;font-size:15px">Warm regards,<br><b>Team {e(owner)}</b></p>
  </td></tr>
  <tr><td style="background:#f4f2fa;padding:16px 28px;font-size:12px;color:#6b6890;line-height:1.5">
    <a href="{e(website)}" style="color:#b60a7f;font-weight:bold;text-decoration:none">{e(website.removeprefix('https://').rstrip('/'))}</a>
    &nbsp;·&nbsp; Organisational and technology partner for the social sector<br>
    You received this email because you submitted interest in the Expert-Guided Assessment.
    Our privacy notice is in the app.
  </td></tr>
</table></td></tr></table></body></html>"""
    return subject, text, html


if __name__ == "__main__":  # check the SMTP settings:  py -3 mailer.py you@example.org
    import sys
    from pathlib import Path

    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
    if len(sys.argv) != 2:
        sys.exit("Usage: py -3 mailer.py <email to send a test to>")
    if not configured():
        sys.exit("SMTP_HOST is not set in .env")
    owner = os.getenv("ASSESSMENT_OWNER") or "Asteya Services Pvt Ltd"
    contact = os.getenv("CONTACT_EMAIL") or "contact@asteyaservices.com"
    subject, text, html = expert_interest_thanks("Test User", "Test NGO", "Phone", "24 Dec 2026",
                                                 "10:00 am to 11:00 am", owner, contact, "https://asteyaservices.com/")
    send(sys.argv[1], "[Test] " + subject, text, html, reply_to=contact, wait=True)
    print("Sent. Check the inbox (and spam folder) of", sys.argv[1])
