"""NGO credibility assessment: entry point.  Run with:  streamlit run app.py"""

from pathlib import Path

import streamlit as st

import db
import ui

ASSETS = Path(__file__).parent / "assets"
st.set_page_config(page_title="NGO Credibility Assessment · Asteya Services",
                   page_icon=str(ASSETS / "asteya_lotus.png"), layout="wide")

problem = db.config_problem()
if problem:
    st.error(problem, title="Database is not set up yet")
    st.stop()


@st.cache_resource(show_spinner="Connecting to the database…")
def prepare_database() -> bool:
    db.ensure_schema()  # creates any missing tables, once per server start
    return True


try:
    prepare_database()
except Exception as e:  # noqa: BLE001 - show any connection problem to the person running the app
    st.error(f"Could not connect to MySQL: {e}", title="Database connection failed")
    st.stop()

st.session_state.setdefault("user", None)
user = st.session_state.user


def sign_out() -> None:
    st.session_state.clear()


if user is None:
    # Register is the landing page; Sign in is reached from its link. No top menu before sign-in.
    pages = [
        st.Page("app_pages/register.py", title="Register", icon=":material/person_add:", default=True,
                help="Create an account for your NGO. You need one to fill in the forms."),
        st.Page("app_pages/signin.py", title="Sign in", icon=":material/login:",
                help="Sign in with the email ID and password you registered with."),
    ]
else:
    pages = [
        st.Page("app_pages/home.py", title="My forms", icon=":material/home:", default=True,
                help="The three assessment forms, with your latest score for each."),
        st.Page("app_pages/assessment.py", title="Fill in", icon=":material/edit_note:",
                help="Answer a form. Every answer is saved as you go."),
        st.Page("app_pages/result.py", title="Score dashboard", icon=":material/insights:",
                help="Your score, module results and gaps from your latest submission."),
        st.Page("app_pages/account.py", title="Account", icon=":material/person:",
                help="Your details and password."),
    ]
    if user["role"] == "admin":
        pages.append(st.Page("app_pages/admin.py", title="Admin", icon=":material/admin_panel_settings:",
                             help="All NGOs, scores and common gaps, with CSV export. Admins only."))

page = st.navigation(pages, position="top" if user else "hidden")
ui.style()

if user is not None:
    # Signed in: logo in Streamlit's fixed top bar. Register/Sign in draw their own fixed bar (auth_ui.py).
    st.logo(ui.LOGO, size="large")
    with st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center"):
        st.caption(f":material/apartment: {user['org_name']} · {user['email']}")
        st.button("Sign out", icon=":material/logout:", on_click=sign_out, type="tertiary")

page.run()
