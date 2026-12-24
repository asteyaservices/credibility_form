"""NGO credibility assessment: entry point.  Run with:  streamlit run app.py"""

import logging
from pathlib import Path

import streamlit as st

import db
import ui

ASSETS = Path(__file__).parent / "assets"
# INFO and above to the console, which systemd puts in the journal ("Mail not sent", proxy warnings...).
# Python's default shows warnings only. Does nothing on later reruns (the handler already exists).
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
UNAVAILABLE = "The assessment is not available right now. Please try again in a few minutes."
st.set_page_config(page_title="Credibility Assessment | Asteya Services Pvt Ltd",
                   page_icon=str(ASSETS / "asteya_lotus.png"), layout="wide")

problem = db.config_problem()
if problem:
    log.error("Database is not set up: %s", problem)  # details for the server log only, never the visitor
    st.error(UNAVAILABLE, title="Service unavailable")
    st.stop()


@st.cache_resource(show_spinner="Connecting to the database…")
def prepare_database() -> bool:
    db.ensure_schema()  # creates any missing tables, once per server start
    return True


try:
    prepare_database()
except Exception as e:  # noqa: BLE001 - the cause goes to the server log; visitors see a plain message
    code = e.args[0] if getattr(e, "args", None) else None
    if code in (1142, 1143, 1044):  # signed in, but a right is missing (the deploy guide lists the full grant)
        log.exception("MySQL account lacks a needed right (it needs SELECT, INSERT, UPDATE, DELETE, CREATE, "
                      "ALTER, INDEX and REFERENCES on the database): %s", e)
    elif code in (1045, 1130, 2003, 2005, 2013):
        log.exception("Could not connect to MySQL (check MYSQL_HOST, the account's host part, and the password)")
    else:
        log.exception("Database start-up failed")
    st.error(UNAVAILABLE, title="Service unavailable")
    st.stop()

st.session_state.setdefault("user", None)
try:
    ui.restore_session()  # a page refresh keeps the person signed in (cookie -> login_sessions)
except Exception:  # noqa: BLE001 - if the lookup fails, show Sign in rather than an error
    pass
try:
    ui.check_account()  # turned off or reset by an admin: signed out; role changes picked up
except Exception:  # noqa: BLE001 - a failed check must not lock the person out
    pass
user = st.session_state.user
must_change = bool(user and user.get("must_change_password"))


if must_change:
    # An admin reset the password: the only page is "choose your own" until that is done.
    pages = [st.Page("app_pages/new_password.py", title="Choose a new password", icon=":material/lock_reset:",
                     default=True)]
elif user is None:
    # Register is the landing page; Sign in is reached from its link. No top menu before sign-in.
    # Someone just signed out by an admin change lands on Sign in, which says why.
    to_signin = "signed_out_note" in st.session_state
    pages = [
        st.Page("app_pages/register.py", title="Register", icon=":material/person_add:", default=not to_signin,
                help="Create an account for your NGO. You need one to fill in the forms."),
        st.Page("app_pages/signin.py", title="Sign in", icon=":material/login:", default=to_signin,
                help="Sign in with the email ID and password you registered with."),
        st.Page("app_pages/privacy.py", title="Privacy notice", icon=":material/policy:",
                help="What personal data we collect, why, and your rights."),
    ]
else:
    pages = [
        st.Page("app_pages/home.py", title="Home", icon=":material/home:", default=True,
                help="Choose an assessment. Your latest score for each is shown."),
        st.Page("app_pages/assessment.py", title="Fill in", icon=":material/edit_note:",
                help="Answer a form. Every answer is saved as you go."),
        st.Page("app_pages/result.py", title="Score dashboard", icon=":material/insights:",
                help="Your score, must-have documents, score by dimension and action plan from your latest submission."),
        st.Page("app_pages/account.py", title="Account", icon=":material/person:",
                help="Your details and password."),
        st.Page("app_pages/guided.py", title="Expert-Guided", icon=":material/support_agent:",
                help="Work with an Asteya expert: documents checked, gap analysis and a one-year plan."),
        st.Page("app_pages/privacy.py", title="Privacy notice", icon=":material/policy:",
                help="What personal data we collect, why, and your rights."),
    ]
    if user["role"] == "admin":
        pages.append(st.Page("app_pages/admin.py", title="Admin", icon=":material/admin_panel_settings:",
                             help="All NGOs and their scores, users and passwords, common gaps, exports. Admins only."))

page = st.navigation(pages, position="top" if user and not must_change else "hidden")
ui.style()
ui.write_cookie()

if must_change:
    st.logo(ui.LOGO, size="large")
elif user is not None:
    # Signed in: logo in Streamlit's fixed top bar. Register/Sign in draw their own fixed bar (auth_ui.py).
    st.logo(ui.LOGO, size="large")
    save_error = db.take_write_error(user["id"])
    if save_error:
        log.error("Autosave failed for user %s: %s", user["id"], save_error)
        st.error("An answer could not be saved. Check your last change and try again.", icon=":material/error:")
    ui.user_menu()  # name button fixed at the top right: org, email, Account, Sign out

page.run()
