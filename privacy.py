"""Privacy notice and consent wording (Digital Personal Data Protection Act, 2023 and DPDP Rules, 2025).

No Streamlit here, so the wording can be tested and hashed on its own. Every consent saved in the
consents table carries NOTICE_VERSION, the SHA-256 of the notice exactly as shown, and the exact
checkbox text, so it can later be shown what a person agreed to.

Change the notice -> change NOTICE_VERSION (a date). Old consent records keep pointing at the old version.
Have the wording checked by your legal adviser before going live; this is a starting point, not legal advice.
"""

from __future__ import annotations

import hashlib
import hmac
import os

NOTICE_VERSION = "2026-12-23"

# Consent purposes (consents.purpose). Each is asked for separately, when it is needed.
ACCOUNT = "account"
EXPERT_GUIDED = "expert_guided"


def account_consent(owner: str) -> str:
    """The Register page checkbox."""
    return (f"I am 18 or older and authorised by my organisation to register it. I have read the privacy notice "
            f"and agree that {owner} may use the details and answers I enter to run my assessments, show my "
            f"results and contact me about them.")


def expert_consent(owner: str) -> str:
    """The Expert-Guided interest checkbox: the paid-service terms and the extra data it needs."""
    return (f"I understand this is a paid service; submitting interest does not commit us, and {owner} will share "
            f"the scope and fee first. I agree that {owner} may use the contact preference and note I give here, "
            f"and any documents I upload later, to contact me, check the documents and prepare our reports.")


def notice(owner: str, contact: str) -> str:
    """The full privacy notice, in Markdown. Plain language, itemised, as Rule 3 of the DPDP Rules asks."""
    return f"""**Who we are.** This assessment is run by **{owner}** (the "Data Fiduciary" under the DPDP Act).
Contact for anything about your data: **{contact}**.

**What we collect, and why**

| Personal data | Why we need it |
|---|---|
| Your name, email ID and phone number | To create your account, sign you in, and contact you about your assessment |
| The registered name of your organisation | To show it on your results and reports |
| Your password | To sign you in. It is stored only as a one-way scrambled code (scrypt); nobody can read it |
| Organisation details (registered as, number of employees, foreign contribution, GST, external adviser) | To decide which questions apply to you |
| Your answers and the key details you enter (such as registration numbers, dates, amounts and links) | To score your assessments, show your Score dashboard and PDF reports, and track your progress |
| Sign-in record (a random session code in a cookie, of which we keep only a scrambled copy; your last sign-in time) | To keep you signed in for up to 30 days and keep your account secure |
| Expert-Guided Assessment, only if you ask for it: how and when to contact you, your note, and the documents you upload | To arrange the call, check your documents and prepare your gap analysis and plan |

Documents you upload may contain personal data of other people, such as trustees, staff or beneficiaries.
Upload only what the parameter needs, and hide details that are not needed (for example Aadhaar numbers).

**What we do not do.** We do not sell your data or use it for advertising. Your answers are seen only by you
and the {owner} team. Our app runs on {owner}'s server; your browser also loads the page fonts from Google
Fonts, which sees your IP address.

**How long we keep it.** For as long as your account is open, or until you withdraw consent or ask us to erase
it, unless a law requires us to keep it longer. A record of your consent, and of its withdrawal, is kept as
proof without your answers.

**Your rights.** Write to **{contact}** from your registered email ID to:
- get a summary of the data we hold about you and how we use it;
- correct, complete or update it;
- **withdraw your consent**. We then stop using your data and erase your account, answers, results and
  uploaded documents. Withdrawing does not affect what was done before it;
- nominate a person to use these rights for you if you die or cannot act;
- raise a grievance. If you are not satisfied with our reply, you can complain to the Data Protection Board
  of India.

You can ask for this notice in English or in any language listed in the Eighth Schedule to the
Constitution of India.

Notice version {NOTICE_VERSION}."""


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def email_sha256(email: str) -> str:
    """Kept with consent records so they can be matched to a person after the account is erased,
    without keeping the email ID itself. With EMAIL_HASH_KEY set (a long random secret in .env, kept out of
    the database and its backups), it is a keyed code: someone holding only a copy of the database cannot
    find out which email IDs it holds by hashing guesses. Never change the key once records exist: old
    codes would stop matching."""
    email = email.strip().lower()
    key = os.getenv("EMAIL_HASH_KEY")
    if key:
        return hmac.new(key.encode("utf-8"), email.encode("utf-8"), hashlib.sha256).hexdigest()
    return sha256(email)


def record(purpose: str, owner: str, contact: str, text: str, source: str) -> dict:
    """What db.create_user / db.assist_create save in the consents table."""
    return {"purpose": purpose, "notice_version": NOTICE_VERSION, "notice_sha256": sha256(notice(owner, contact)),
            "consent_text": text, "source": source}
