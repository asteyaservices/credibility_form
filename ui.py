"""Shared UI helpers: form metadata, per-session answer store, question cards.

Every change a user makes is queued for MySQL in its widget callback and written by a
background worker within moments (db.save_*_later), so clicks do not wait for the database.
"""

from __future__ import annotations

import calendar
import ipaddress
import logging
import os
import time
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st

import db
import guided
import scoring
from questions import FIRST_LOOK, MODULES, QUESTIONS, QUICK_IDS

log = logging.getLogger(__name__)

# Wording from "Credibility Assessment Web Forms Preview v1.8.html"
OWNER = os.getenv("ASSESSMENT_OWNER") or "Asteya Services Pvt Ltd"
CONTACT = os.getenv("CONTACT_EMAIL") or "contact@asteyaservices.com"
MISSION = "Our mission: Build a Credible and Effective Social Sector."
ORG_LABEL = "Registered full name of the organisation"
FORMS = {
    "first": {"name": "First look credibility", "about": "10 questions on your website and social media.",
              "short": "A quick look at how your NGO appears online: website and social media."},
    "quick": {"name": "Quick diagnostic", "about": "A shorter check: 40 key parameters across all 8 dimensions.",
              "short": "A shorter check: 40 key parameters across all 8 dimensions."},
    "detailed": {"name": "Detailed diagnostic",
                 "about": "The full check. No uploads: you enter key details from each document, such as its number and date.",
                 "short": "The full check. No uploads: you enter key details from each document."},
    "guided": {"name": guided.NAME, "about": guided.ABOUT,
               "short": "The Detailed diagnostic with an Asteya expert, who checks your documents."},
}
SELF_FORMS = ("first", "quick", "detailed")  # open to every NGO; "guided" opens once Asteya accepts a request
PROOF_FORMS = ("detailed", "guided")  # key details are checked
STATUS = {"A": "Available", "N": "Not Available", "D": "Applied/Draft", "X": "NA"}
BAND = {"high": ("90% or above", "green", "#0AAC23"), "mid": ("75% to 89.9%", "orange", "#FBB315"),
        "low": ("Below 75%", "red", "#DC3C3D")}
PROFILE_FIELDS = [
    ("legal", "Registered as", ["Trust", "Society", "Section 8 company"]),
    ("employees", "Number of employees", None),
    ("fc", "Do you receive foreign contribution?", ["Yes", "No"]),
    ("gst", "Are your commercial receipts above the GST registration limit?", ["Yes", "No"]),
    ("adviser", "Has the Board decided to seek an External Advisory Board Member?", ["Yes", "No"]),
]
QUESTION_TEXT = {q["id"]: q["text"] for q in QUESTIONS + FIRST_LOOK}
MODULE_NAME = {m["id"]: m["name"] for m in MODULES}
# Dates in the forms are three boxes (Day, Month, Year), not a calendar: Streamlit's calendar lists only
# 20 years at a time, so a 1950 registration date took six year picks to reach.
DATE_PARTS = ("dd", "mm", "yy")
DAYS = tuple(range(1, 32))
MONTH_NUMS = tuple(range(1, 13))
MONTH_FULL = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
              "October", "November", "December")
FIRST_YEAR = 1850  # the earliest date the forms accept (scoring._date agrees)
YEARS_BACK, YEARS_AHEAD = 5, 30  # year list for expiry and upcoming dates, around this year


MODULE_ICON = {"C": ":material/gavel:", "F": ":material/account_balance:", "G": ":material/groups:",
               "H": ":material/badge:", "M": ":material/computer:", "L": ":material/flag:",
               "P": ":material/assignment:", "R": ":material/volunteer_activism:"}
FORM_ICON = {"first": ":material/travel_explore:", "quick": ":material/bolt:", "detailed": ":material/fact_check:",
             "guided": ":material/support_agent:"}


ASSETS = Path(__file__).resolve().parent / "assets"
LOTUS = str(ASSETS / "asteya_lotus.png")
LOGO = str(ASSETS / "asteya_logo.svg")
FORM_SIZE = {"first": "10 questions", "quick": "40 parameters", "detailed": "180 parameters",
             "guided": "180 parameters, with documents"}


def style() -> None:
    """Brand surfaces the theme cannot set: white cards with soft shadows, the hero panel, tiles.

    Colours, fonts and radii come from .streamlit/config.toml. These rules only target classes that
    Streamlit generates from this app's own keys (st-key-card_*, st-key-hero, ...), not Streamlit's
    internal class names, so they survive Streamlit upgrades.
    """
    st.html("""<style>
      /* No ⋮ menu (Print, Record screen, ...): Streamlit Cloud can add items even in "minimal" mode */
      [data-testid="stMainMenu"] { display: none; }
      /* Signed-in top bar: white with a hairline (Register/Sign in override this in auth_ui.py) */
      [data-testid="stHeader"] { background: rgba(255,255,255,.88); backdrop-filter: blur(8px);
        -webkit-backdrop-filter: blur(8px); border-bottom: 1px solid #ece8f8; }
      /* Top menu shows only Home, Score dashboard (and Admin). "Fill in" is opened from the form
         cards on Home (so is Expert-Guided), and Account sits in the name menu at the right, so their
         tabs are hidden. The pages stay registered, so st.switch_page and page links to them still work. */
      [data-testid="stTopNavLinkContainer"]:has(a[href$="/assessment"]),
      [data-testid="stTopNavLinkContainer"]:has(a[href$="/account"]),
      [data-testid="stTopNavLinkContainer"]:has(a[href$="/guided"]),
      [data-testid="stTopNavLinkContainer"]:has(a[href$="/privacy"]),
      [data-testid="stSidebarNavLinkContainer"]:has(a[href$="/assessment"]),
      [data-testid="stSidebarNavLinkContainer"]:has(a[href$="/account"]),
      [data-testid="stSidebarNavLinkContainer"]:has(a[href$="/guided"]),
      [data-testid="stSidebarNavLinkContainer"]:has(a[href$="/privacy"]) { display: none; }
      /* Phones: Streamlit moves the menu into a side panel opened by a ☰ button at the top right.
         It sits just after the logo, so the logo gets smaller and the account menu shows only its icon. */
      @media (max-width: 640px) {
        [data-testid="stHeaderLogo"] { height: 30px !important; }  /* !important: base rules come later */
        .st-key-user_menu { right: 16px !important; top: 12px !important; }
        .st-key-user_menu button { padding: 2px 8px !important; }
        .st-key-user_menu button [data-testid="stMarkdownContainer"] { display: none; }
      }
      /* Larger header logo so the 'NGO CREDIBILITY ASSESSMENT' line is readable */
      [data-testid="stHeaderLogo"] { height: 40px; max-width: none; }
      /* Account menu, fixed at the right end of the top bar */
      .st-key-user_menu { position: fixed; top: 11px; right: 28px; z-index: 999991; width: auto !important; }
      .st-key-user_menu button { border-radius: 999px; border: 1px solid #ddd6f3; background: #fff;
        padding: 2px 14px 2px 10px; box-shadow: 0 2px 8px rgba(69,47,163,.06); }
      .st-key-user_menu button:hover { border-color: #452fa3; }
      [class*="st-key-card_"], [class*="st-key-q_"] {
        background: #ffffff;
        box-shadow: 0 1px 2px rgba(28,26,58,.04), 0 8px 24px rgba(69,47,163,.06);
      }
      [class*="st-key-card_form_"] {
        border-radius: 18px; border: 1px solid #ece8f8; padding: 1.4rem 1.6rem 1.5rem;
        box-shadow: 0 2px 6px rgba(28,26,58,.05), 0 24px 56px rgba(69,47,163,.14);
      }
      .st-key-hero, .st-key-welcome {
        background: radial-gradient(130% 140% at 0% 0%, #ffffff 0%, #f0ebff 48%, #fce8f3 100%);
        border: 1px solid #ebe5f9;
        border-radius: 22px;
        padding: 1.6rem 1.8rem;
      }
      .st-key-welcome { padding: 1.6rem 2rem; }
      .st-key-hero h2 { line-height: 1.15; letter-spacing: -0.02em; padding-top: 0; }
      [class*="st-key-tile_"] {
        background: rgba(255,255,255,.82);
        border: 1px solid #ece7f8;
        border-radius: 14px;
        padding: 0.5rem 0.8rem;
      }

      /* ---- Page header band (Fill in, Score dashboard, Account, Admin) ---- */
      .pg-band { display: flex; align-items: center; justify-content: space-between; gap: 24px; flex-wrap: wrap;
        background: radial-gradient(120% 160% at 0% 0%, #ffffff 0%, #f1ecff 55%, #f8eefb 100%);
        border: 1px solid #ebe5f9; border-radius: 22px; padding: 24px 30px; }
      .pg-band > div:first-child { flex: 1 1 360px; min-width: 0; }
      .pg-eyebrow { font-size: .72rem; letter-spacing: .26em; color: #7b72b8; font-weight: 600; text-transform: uppercase; }
      .pg-band h1 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 1.95rem; color: #1c1a3a;
        letter-spacing: -0.02em; line-height: 1.15; margin: 6px 0 6px; padding: 0; }
      .pg-band p { color: #5d5a77; margin: 0; font-size: .95rem; line-height: 1.5; }
      .pg-stats { display: flex; gap: 12px; flex-wrap: wrap; }
      .pg-stat { background: #fff; border: 1px solid #e8e2f8; border-radius: 16px; padding: 14px 20px; min-width: 150px;
        box-shadow: 0 6px 18px rgba(69,47,163,.05); }
      .pg-stat b { display: block; font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.55rem; color: #2a1f7a; line-height: 1.2; }
      .pg-stat span { font-size: .8rem; color: #6b6890; }
      .pg-stat.wide { min-width: 280px; }
      .pg-bar { height: 8px; border-radius: 99px; background: #eeeaf8; overflow: hidden; margin: 8px 0 6px; }
      .pg-bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #452fa3, #9b54cf); }
      .pg-pill { display: inline-flex; align-items: center; gap: 4px; font-size: .76rem; font-weight: 600;
        border-radius: 999px; padding: 3px 10px; }
      .pg-pill i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 15px; }
      /* Band fills from the brief (#C6EFCE / #FFEB9C / #FFC7CE / #D9D9D9), dark text for contrast */
      .pg-pill.high { background: #C6EFCE; color: #0b5d1e; } .pg-pill.mid { background: #FFEB9C; color: #5c4200; }
      .pg-pill.low { background: #FFC7CE; color: #7d1622; } .pg-pill.na { background: #D9D9D9; color: #3d3a58; }
      .pg-h2 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 1.25rem; color: #1c1a3a;
        display: flex; align-items: center; gap: 10px; margin: 0; }
      .pg-h2 i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 22px; color: #452fa3;
        width: 38px; height: 38px; border-radius: 12px; background: #efeafd; display: inline-flex;
        align-items: center; justify-content: center; }
      .pg-h2 small { font-family: Inter, sans-serif; font-weight: 500; font-size: .85rem; color: #6b6890; margin-left: auto; }
      .pg-sub { font-size: .9rem; color: #5d5a77; margin: 2px 0 0; }

      /* ---- Form picker (segmented control above the page header) ---- */
      .st-key-form_pick button, .st-key-result_pick button { min-height: 40px; padding: 0 18px; }

      /* ---- Question cards ---- */
      [class*="st-key-q_"] { border-radius: 16px; }
      .qc-head { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
      .qc-more { margin-top: 10px; border: 1px solid #e8e4f5; border-radius: 10px; background: #fff; }
      .qc-more summary { cursor: pointer; list-style: none; display: flex; align-items: center; gap: 8px;
        padding: 8px 12px; font-size: .9rem; color: #3d3a58; }
      .qc-more summary::-webkit-details-marker { display: none; }
      .qc-more summary::after { content: "expand_more"; font-family: 'Material Symbols Rounded'; margin-left: auto;
        font-size: 20px; transition: transform .15s; }
      .qc-more[open] summary::after { transform: rotate(180deg); }
      .qc-more summary i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 18px; color: #452fa3; }
      .qc-more summary:focus-visible { outline: 3px solid #452fa3; outline-offset: 2px; border-radius: 10px; }
      .qc-more p { margin: 0; padding: 0 14px 6px; color: #3d3a58; font-size: .92rem; line-height: 1.55; }
      .qc-more small { display: block; padding: 0 14px 10px; color: #6b6890; font-size: .8rem; }
      .qc-code { font-size: .74rem; font-weight: 700; letter-spacing: .05em; color: #452fa3; background: #efeafd;
        border-radius: 6px; padding: 3px 8px; }
      .qc-state { margin-left: auto; display: inline-flex; align-items: center; gap: 4px; font-size: .76rem;
        font-weight: 600; border-radius: 999px; padding: 3px 10px; white-space: nowrap; }
      .qc-state i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 15px; }
      .qc-state.ok { background: #e3f6e7; color: #0b6b22; }
      .qc-state.todo { background: #f1eff8; color: #6b6890; }
      .qc-state.need { background: #ffe4e7; color: #a01c2c; }
      .qc-state.lock { background: #fff4d6; color: #7a5300; }
      .qc-text { font-weight: 600; font-size: 1.02rem; color: #1c1a3a; line-height: 1.5; }
      /* Date fields: the field's own label above its Day / Month / Year boxes, sized like a widget label */
      .qf-label { margin: 0; font-size: .875rem; line-height: 1.6; }
      .qf-note { margin: 0; font-size: .8rem; line-height: 1.45; color: #6b6890; }
      .qf-note.bad { color: #a01c2c; }
      /* Answer buttons: roomier, and the chosen one coloured by meaning (Available, Not, Draft, NA).
         Streamlit marks the chosen segment with aria-checked; the order of options is fixed. */
      [class*="st-key-q_"] button[data-variant="segmented_control"] { min-height: 40px; padding: 0 18px; font-weight: 500; }
      [class*="st-key-q_"] button[data-variant="segmented_control"][aria-checked="true"] { font-weight: 600; }
      [class*="st-key-q_"] button[data-variant="segmented_control"][aria-checked="true"]:nth-child(1) {
        background: #e3f6e7 !important; border-color: #0aac23 !important; color: #0b6b22 !important; }
      [class*="st-key-q_"] button[data-variant="segmented_control"][aria-checked="true"]:nth-child(2) {
        background: #ffe4e7 !important; border-color: #dc3c3d !important; color: #a01c2c !important; }
      [class*="st-key-q_"] button[data-variant="segmented_control"][aria-checked="true"]:nth-child(3) {
        background: #fff1c7 !important; border-color: #e0a100 !important; color: #7a5300 !important; }
      [class*="st-key-q_"] button[data-variant="segmented_control"][aria-checked="true"]:nth-child(4) {
        background: #eceaf3 !important; border-color: #8a86a6 !important; color: #3d3a58 !important; }
      [class*="st-key-q_"] [data-testid="stExpander"] details { border-color: #ece8f8; border-radius: 10px; }
      [class*="st-key-q_"] [data-testid="stExpander"] summary { padding-top: 6px; padding-bottom: 6px; }
      [class*="st-key-q_"] [data-testid="stExpander"] summary p { font-size: .88rem; color: #5d5a77; }

      /* ---- Section list (Quick / Detailed) ---- */
      /* Sticky section list: the column's block holds the list's layout wrapper, which is what sticks */
      [data-testid="stColumn"]:has(.st-key-card_nav) { align-self: stretch; }
      [data-testid="stLayoutWrapper"]:has(> .st-key-card_nav) { position: sticky; top: 76px; }
      .st-key-card_nav { gap: 1px; }
      .st-key-card_nav [class*="st-key-nav_"] button { justify-content: flex-start; width: 100%; min-height: 0;
        padding: 6px 10px; border-radius: 10px; transition: background .12s; }
      .st-key-card_nav [class*="st-key-nav_"] button:hover { background: #f6f4fd; }
      .st-key-card_nav [class*="st-key-nav_"] button > div,
      .st-key-card_nav [class*="st-key-nav_"] button [data-testid="stMarkdownContainer"] { width: 100%; justify-content: flex-start; }
      .st-key-card_nav [class*="st-key-nav_"] button p { font-size: .9rem; color: #1c1a3a; text-align: left; }
      .nav-title { font-size: .72rem; letter-spacing: .2em; font-weight: 600; color: #7b72b8; padding: 2px 10px 6px; }

      /* ---- Step footer: Previous / Next / Submit ---- */
      .st-key-card_stepper { border-radius: 16px; }
      .st-key-card_stepper button { min-height: 44px; }

      @media (max-width: 900px) {
        [data-testid="stLayoutWrapper"]:has(> .st-key-card_nav) { position: static; }
        .pg-band { padding: 20px; }
        .pg-band h1 { font-size: 1.55rem; }
        .pg-stat { flex: 1 1 140px; }
      }
      @media (max-width: 640px) {
        .st-key-form_pick button, .st-key-result_pick button { padding: 0 10px; min-height: 36px; }
        .st-key-form_pick p, .st-key-result_pick p { font-size: .82rem; }
        .pg-stat.wide { min-width: 0; }
      }
    </style>""")


def page_header(eyebrow: str, title: str, lead: str = "", stats: str = "") -> None:
    """The page's title band: small caps line, title, one sentence, and optional stat boxes on the right.
    Arguments are plain text except stats, which is ready HTML (escape any user text in it)."""
    lead_html = f"<p>{escape(lead)}</p>" if lead else ""
    eyebrow_html = f'<div class="pg-eyebrow">{escape(eyebrow)}</div>' if eyebrow else ""
    st.html(f"""<div class="pg-band"><div>{eyebrow_html}
      <h1>{escape(title)}</h1>{lead_html}</div>{f'<div class="pg-stats">{stats}</div>' if stats else ""}</div>""")


def section_title(icon: str, title: str, side: str = "", sub: str = "") -> None:
    """A section heading with an icon tile; side is a short note at the right (plain text)."""
    name = icon.removeprefix(":material/").removesuffix(":")
    st.html(f'<div class="pg-h2"><i>{name}</i>{escape(title)}'
            f'{f"<small>{escape(side)}</small>" if side else ""}</div>'
            f'{f"<p class=pg-sub>{escape(sub)}</p>" if sub else ""}')


def scroll_to(key: str) -> None:
    """Scroll the element with this widget/container key into view and outline it briefly."""
    n = st.session_state["_scroll_nonce"] = st.session_state.get("_scroll_nonce", 0) + 1
    st.html(f"""<script>/*{n}*/
      setTimeout(() => {{
        const el = document.querySelector('.st-key-{key}');
        if (!el) return;
        el.scrollIntoView({{block: "center"}});
        el.style.outline = "3px solid #8a74e0"; el.style.outlineOffset = "2px";
        setTimeout(() => {{ el.style.outline = ""; }}, 2500);
      }}, 250);
    </script>""", unsafe_allow_javascript=True)


def scroll_to_top() -> None:
    """Scroll the page back to the top (used after moving to another section)."""
    n = st.session_state["_scroll_nonce"] = st.session_state.get("_scroll_nonce", 0) + 1
    st.html(f"""<script>/*{n}*/
      for (const el of [document.querySelector('[data-testid="stMain"]'),
                        document.querySelector('[data-testid="stAppViewContainer"]'), document.scrollingElement])
        if (el) el.scrollTo({{top: 0, behavior: "instant"}});
    </script>""", unsafe_allow_javascript=True)


# ---------- Staying signed in across a refresh ----------
# Streamlit forgets st.session_state when the page is reloaded. On sign-in we give the browser a random
# token in a cookie (its hash is stored in login_sessions); a new session reads it back in restore_session().
COOKIE = "asteya_session"
USER_KEYS = ("id", "name", "email", "phone", "org_name", "role")


def csv_safe(value):
    """Text that Excel or Sheets would run as a formula (=, +, -, @, tab, carriage return at the start)
    gets a leading apostrophe, so an organisation name like =HYPERLINK(...) stays plain text in exports."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def csv_bytes(df) -> bytes:
    """A table as CSV for download, safe to open in Excel (formula injection), with a BOM so Excel reads
    Indian-language text correctly."""
    import pandas as pd

    safe = df.copy()
    for col in safe.columns:
        if not (pd.api.types.is_numeric_dtype(safe[col]) or pd.api.types.is_datetime64_any_dtype(safe[col])):
            safe[col] = safe[col].astype(object).map(csv_safe)
    return safe.to_csv(index=False).encode("utf-8-sig")


_proxy_warned = False


def client_ip() -> str | None:
    """The visitor's IP address, for attempt limits. Behind the nginx proxy (deploy/), set TRUST_PROXY=1 so
    the address the proxy passes on (X-Real-IP, else the last X-Forwarded-For entry) is used.
    Returns None when no real address is known: then only per-account limits apply, never one limit
    shared by everyone. That covers loopback, and a proxy in front without TRUST_PROXY (proxy headers
    present): Streamlit would then see the proxy's address (another machine, a Docker network) for every
    visitor, and 30 registrations from anyone would block everyone."""
    global _proxy_warned
    try:
        headers = st.context.headers
        if os.getenv("TRUST_PROXY") == "1":
            ip = (headers.get("X-Real-IP") or "").strip()
            if not ip:
                ip = (headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
        elif headers.get("X-Forwarded-For") or headers.get("X-Real-IP"):
            if not _proxy_warned:
                _proxy_warned = True
                log.warning("A proxy is in front of the app but TRUST_PROXY=1 is not set: per-address "
                            "sign-in and registration limits are off. Set TRUST_PROXY=1 (deploy/README.md).")
            return None
        else:
            ip = st.context.ip_address or ""
    except Exception:  # noqa: BLE001 - no request context (tests)
        return None
    return limit_key(ip)


def limit_key(ip: str) -> str | None:
    """The address a limit counts against. One IPv6 user usually holds a whole /64 network and can pick any
    address in it, so IPv6 addresses are grouped by their /64."""
    if not isinstance(ip, str) or ip.strip() in ("", "127.0.0.1", "::1", "localhost"):
        return None
    ip = ip.strip()
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if addr.version == 6:
        if addr.ipv4_mapped:  # ::ffff:203.0.113.5 is the IPv4 address 203.0.113.5
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def session_user_from(row: dict) -> dict:
    return {k: row[k] for k in USER_KEYS} | {"must_change_password": bool(row.get("must_change_password"))}


def sign_in_as(row: dict) -> None:
    """Sign this user in for this browser session and remember them for later visits."""
    st.session_state.user = session_user_from(row)
    try:
        token = db.create_session(row["id"])
    except Exception:  # noqa: BLE001 - e.g. login_sessions table not created yet: sign in without "remember me"
        return
    st.session_state["_session_token"] = token
    st.session_state["_cookie"] = ("set", token)  # written by write_cookie() on the next run


def restore_session() -> None:
    """Once per browser session: sign back in from the cookie, if it holds a valid token."""
    if st.session_state.get("user") is not None or st.session_state.get("_cookie_checked"):
        return
    st.session_state["_cookie_checked"] = True
    token = st.context.cookies.get(COOKIE)
    if not token:
        return
    row = db.session_user(token)
    if row:
        st.session_state.user = session_user_from(row)
        st.session_state["_session_token"] = token
    else:  # expired or signed out elsewhere: drop the stale cookie
        st.session_state["_cookie"] = ("clear", "")


def write_cookie() -> None:
    """Set or clear the sign-in cookie in the browser, when sign-in or sign-out asked for it."""
    action = st.session_state.pop("_cookie", None)
    if not action:
        return
    kind, token = action
    age = db.SESSION_DAYS * 86400 if kind == "set" else 0
    st.html(f"""<script>
      document.cookie = "{COOKIE}={token}; path=/; max-age={age}; SameSite=Lax" +
        (location.protocol === "https:" ? "; Secure" : "");
    </script>""", unsafe_allow_javascript=True)


def sign_out() -> None:
    try:
        db.delete_session(st.session_state.get("_session_token"))
    except Exception:  # noqa: BLE001 - signing out must always work, even if MySQL is unreachable
        pass
    st.session_state.clear()
    st.query_params.clear()  # the next person should not land on this form's address
    st.session_state["_cookie_checked"] = True  # do not sign back in from this page's old cookie
    st.session_state["_cookie"] = ("clear", "")


@st.cache_data(ttl=60, max_entries=5000, show_spinner=False)
def _account_status(user_id: int, token: str | None) -> dict | None:
    return db.user_status(user_id, token)


def forget_account_status() -> None:
    """After an admin change or a password change: the next page load reads the account afresh."""
    _account_status.clear()


def check_account() -> None:
    """On every page load (read from MySQL at most once a minute per user): pick up a role change, and
    sign out an account that was turned off, whose password an admin has reset, or whose sign-in in this
    browser was ended by a password change or "Sign out everywhere"."""
    u = st.session_state.get("user")
    if not u:
        return
    s = _account_status(u["id"], st.session_state.get("_session_token"))
    note = None
    if s is None:  # erased on request
        note = "This account has been erased."
    elif not s["active"]:
        note = f"This account is turned off. Write to {CONTACT}."
    elif s["must_change_password"] and not u.get("must_change_password"):
        note = "Your password was reset by an admin. Sign in with the temporary password you were given."
    elif s.get("session_ok") is not None and not s["session_ok"]:  # password changed elsewhere, or "Sign out everywhere"
        note = "You were signed out of this browser. Please sign in again."
    if note:
        sign_out()  # clears session state: put back what the rest of this page load reads
        st.session_state.user = None
        st.session_state["signed_out_note"] = note
        return
    u["role"] = s["role"]


def user_menu() -> None:
    """The signed-in person's name at the top right; opens org, email, Account and Sign out."""
    u = user()
    with st.container(key="user_menu"):
        first = u["name"].split()[0] if u["name"].strip() else "Account"
        first = first[:1].upper() + first[1:]  # "satyam" -> "Satyam"; leaves "McRae" as typed
        with st.popover(first, icon=":material/account_circle:"):
            st.markdown(f"**{md(u['name'])}**")
            st.caption(f":material/apartment: {md(u['org_name'])}  \n:material/mail: {md(u['email'])}")
            st.divider()
            st.page_link("app_pages/account.py", label="Account and password", icon=":material/manage_accounts:")
            st.page_link("app_pages/privacy.py", label="Privacy notice", icon=":material/policy:")
            st.button("Sign out", icon=":material/logout:", on_click=sign_out, type="tertiary")


def band_card(key: str, band: str) -> None:
    """Fill one keyed card with its band colour (green / amber / red)."""
    fill, edge = {"high": ("#d7f5dc", "#a8e6b4"), "mid": ("#fff1c7", "#f6d98a"),
                  "low": ("#ffdde1", "#f6b3bc")}[band]
    st.html(f"<style>.st-key-{key} {{ background: {fill}; border-color: {edge} !important; }}</style>")


def icon_tile(key: str, icon: str, size: int = 44) -> None:
    """A gradient square with a white Material Symbols icon (uses the icon font Streamlit already loads)."""
    name = icon.removeprefix(":material/").removesuffix(":")
    st.html(
        f'<div style="width:{size}px;height:{size}px;border-radius:12px;display:flex;align-items:center;'
        f'justify-content:center;background:linear-gradient(135deg,#452fa3 0%,#b60a7f 100%);'
        f'box-shadow:0 6px 14px rgba(69,47,163,.25)">'
        f'<span style="font-family:\'Material Symbols Rounded\';font-size:{round(size * .55)}px;color:#fff;'
        f'line-height:1;font-variation-settings:\'FILL\' 0,\'wght\' 500">{name}</span></div>',
        width="content")


def today() -> str:
    return date.today().isoformat()


def user() -> dict:
    return st.session_state.user


def md(text: str) -> str:
    """Escape characters Markdown would treat as formatting."""
    for ch in "\\*_`$~#[]<>":
        text = text.replace(ch, "\\" + ch)
    return text


def questions_for(form: str) -> list[dict]:
    if form == "first":
        return FIRST_LOOK
    if form == "quick":
        return [q for q in QUESTIONS if q["id"] in QUICK_IDS]
    return QUESTIONS


# ---------- Session store, loaded from MySQL once per session ----------

def answers(form: str) -> dict:
    store = st.session_state.setdefault("answers", {})
    if form not in store:
        store[form] = db.load_answers(user()["id"], form)
    return store[form]


def profile() -> dict:
    if "profile" not in st.session_state:
        st.session_state.profile = db.get_profile(user()["id"])
    return st.session_state.profile


def submissions() -> list[dict]:
    """This user's submissions, newest first. Loaded once per session; forget_submissions() after a submit."""
    if "submissions" not in st.session_state:
        st.session_state.submissions = db.user_submissions(user()["id"])
    return st.session_state.submissions


@st.cache_data(max_entries=500, show_spinner=False)
def _snapshot(user_id: int, submission_id: int) -> dict | None:
    # Shared cache: the user ID is part of the key and the query checks ownership.
    return db.submission_snapshot(user_id, submission_id)


def submission_snapshot(submission_id: int, owner_id: int | None = None) -> dict | None:
    """Answers a submission was scored on (None if it is not owner_id's). owner_id is the signed-in user
    unless an admin is viewing an NGO (the caller checks the admin role). Never changes once saved."""
    return _snapshot(owner_id or user()["id"], submission_id)


def forget_submissions() -> None:
    st.session_state.pop("submissions", None)


@st.cache_data(max_entries=2000, show_spinner=False)
def submission_detail(submission_id: int) -> tuple[list[dict], list[dict]]:
    """Module scores and gaps of one submission. A submission never changes once saved, so this is
    cached for good (shared across sessions, keyed by id; pages only ask for the user's own ids)."""
    return db.submission_modules(submission_id), db.submission_gaps(submission_id)


def assist() -> dict | None:
    """This NGO's latest Expert-Guided request (None if it never sent one). Read again after a minute,
    so an admin accepting or closing it reaches a session that is already open."""
    now = time.monotonic()
    if "assist" not in st.session_state or now - st.session_state.get("assist_at", 0) > 60:
        st.session_state.assist = db.assist_latest(user()["id"])
        st.session_state.assist_at = now
    return st.session_state.assist


def forget_assist() -> None:
    st.session_state.pop("assist", None)


def fill_forms() -> list[str]:
    """Forms this NGO can fill in now: the three self-checks, plus the Expert-Guided Assessment while
    Asteya's engagement is open (accepted)."""
    a = assist()
    return list(SELF_FORMS) + (["guided"] if a and a["status"] == "accepted" else [])


def guided_docs() -> list[dict]:
    """This NGO's uploaded documents (Expert-Guided Assessment). Loaded once per session."""
    if "guided_docs" not in st.session_state:
        st.session_state.guided_docs = db.documents(user()["id"], "upload")
    return st.session_state.guided_docs


def forms_started() -> set[str]:
    """Forms with at least one answer: from answers already loaded in this session, else one query."""
    if "forms_started" not in st.session_state:
        st.session_state.forms_started = db.forms_started(user()["id"])
    loaded = {f for f, ans in st.session_state.get("answers", {}).items()
              if any(a.get("status") for a in ans.values())}
    return st.session_state.forms_started | loaded


def profile_done(p: dict) -> bool:
    return all(p.get(k) not in (None, "") for k, _, _ in PROFILE_FIELDS)


def compute(form: str, ans: dict, prof: dict) -> dict:
    qs = questions_for(form)
    if form == "first":
        return scoring.evaluate_first(qs, ans)
    return scoring.evaluate(qs, MODULES, ans, prof, today(), proof=form in PROOF_FORMS)


def _answer(form: str, qid: str) -> dict:
    return answers(form).setdefault(qid, {"status": None, "naReason": "", "link": "", "info": {}})


# ---------- Callbacks: update the session store and MySQL ----------

def _closed(form: str) -> bool:
    """Expert-Guided answers can change only while Asteya's engagement is open: read the request afresh on
    every change (not the one-minute copy), so closing it stops edits at once."""
    if form != "guided":
        return False
    forget_assist()
    if (assist() or {}).get("status") == "accepted":
        return False
    st.session_state["flash_guided"] = "This Expert-Guided Assessment is closed, so the change was not saved."
    return True


def _on_status(form: str, qid: str, key: str) -> None:
    if _closed(form):
        return
    a = _answer(form, qid)
    a["status"] = st.session_state[key]
    db.save_answer_later(user()["id"], form, qid, a)


def _on_text(form: str, qid: str, attr: str, key: str) -> None:
    if _closed(form):
        return
    a = _answer(form, qid)
    a[attr] = (st.session_state[key] or "").strip()
    db.save_answer_later(user()["id"], form, qid, a)


def _to_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, list):  # multi-select
        return scoring.MULTI_SEP.join(v)
    if isinstance(v, float):
        return ("%f" % v).rstrip("0").rstrip(".")
    return str(v).strip()


def _on_field(form: str, qid: str, fkey: str, key: str, ftype: str) -> None:
    if _closed(form):
        return
    value = _to_text(st.session_state[key])
    if ftype in ("pan", "tan", "gst"):
        value = value.upper()
    _answer(form, qid)["info"][fkey] = value
    db.save_detail_later(user()["id"], form, qid, fkey, value)


def _on_none(form: str, qid: str, fkey: str, key: str) -> None:
    if _closed(form):
        return
    value = "none" if st.session_state[key] else ""
    _answer(form, qid)["info"][fkey] = value
    db.save_detail_later(user()["id"], form, qid, fkey, value)


def _iso(day: int | None, month: int | None, year: int | None) -> str | None:
    """The ISO date for three chosen parts, or None while a part is missing or the day does not exist."""
    if not (day and month and year):
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:  # 31 April, 29 February in a non-leap year
        return None


def _on_date(form: str, qid: str, fkey: str, key: str) -> None:
    """Day, month or year changed: save the date once all three form a real date, otherwise save it as empty,
    so the score never counts a date the boxes do not show."""
    if _closed(form):
        return
    value = _iso(*(st.session_state.get(f"{key}_{p}") for p in DATE_PARTS)) or ""
    info = _answer(form, qid)["info"]
    if info.get(fkey, "") != value:
        info[fkey] = value
        db.save_detail_later(user()["id"], form, qid, fkey, value)


# ---------- Rendering ----------

def _note(text: str, bad: bool = False) -> None:
    """A small line under a field. Escaped, because it can quote saved values."""
    st.html(f'<p class="qf-note{" bad" if bad else ""}">{escape(text)}</p>')


def _years(t: str, saved: int | None) -> list[int]:
    """Year choices. Past dates (registrations, meetings held): this year first, back to 1850. Expiry and
    upcoming dates: from five years ago to 30 ahead, oldest first. A saved year outside the list is added,
    so every saved date still shows."""
    this = int(today()[:4])
    if t == "d":
        years = list(range(this, FIRST_YEAR - 1, -1))
    else:
        years = list(range(this - YEARS_BACK, this + YEARS_AHEAD + 1))
    if saved is not None and saved not in years:
        years = sorted(years + [saved], reverse=t == "d")
    return years


def _date_field(form: str, q: dict, f: dict, raw: str, key: str) -> None:
    """A date as Day, Month and Year boxes, saved as an ISO date once all three form a real date.
    Typing filters each list: "195" in Year shows 1950 to 1959."""
    t, label = f["type"], f["label"]
    none = t == "eo" and raw == "none"
    d = None if none else scoring._date(raw)
    # "Does not expire" shows its own empty boxes, so unticking it brings back empty boxes that match the
    # saved "", not a date that is no longer saved.
    keys = [f"{key}_{p}{'_off' if none else ''}" for p in DATE_PARTS]
    args = (form, q["id"], f["key"], key)
    years = _years(t, d.year if d else None)
    with st.container(gap="xxsmall"):
        st.html(f'<p class="qf-label">{escape(label)}</p>')
        with st.container(horizontal=True, gap="xsmall", wrap=False):
            day = st.selectbox(f"{label}: day", DAYS, index=d.day - 1 if d else None, placeholder="Day",
                               filter_mode="prefix", disabled=none, label_visibility="collapsed",
                               key=keys[0], on_change=_on_date, args=args)
            month = st.selectbox(f"{label}: month", MONTH_NUMS, index=d.month - 1 if d else None,
                                 format_func=lambda m: MONTH_FULL[m - 1][:3], placeholder="Month",
                                 filter_mode="prefix", disabled=none, label_visibility="collapsed",
                                 key=keys[1], on_change=_on_date, args=args)
            year = st.selectbox(f"{label}: year", years, index=years.index(d.year) if d else None,
                                placeholder="Year", filter_mode="prefix", disabled=none,
                                label_visibility="collapsed", key=keys[2], on_change=_on_date, args=args)
        missing = [name for name, v in (("day", day), ("month", month), ("year", year)) if not v]
        if 0 < len(missing) < 3:
            _note(f"Also choose the {' and '.join(missing)} to save this date.")
        elif not missing and _iso(day, month, year) is None:
            _note(f"{MONTH_FULL[month - 1]} {year} has only {calendar.monthrange(year, month)[1]} days. "
                  "Choose another day.", bad=True)
    if t == "eo":
        st.checkbox("Does not expire", value=none, key=key + "_none", on_change=_on_none,
                    args=(form, q["id"], f["key"], key + "_none"))


def _field(form: str, q: dict, f: dict, raw: str) -> None:
    key = f"{form}_{q['id']}_{f['key']}"
    t, label = f["type"], f["label"]
    args = (form, q["id"], f["key"], key, t)
    if t == "s" and f.get("multi"):
        opts = f["options"]
        saved = [o for o in (raw or "").split(scoring.MULTI_SEP) if o]
        st.multiselect(label, opts, default=[o for o in saved if o in opts], placeholder="Choose one or more",
                       key=key, on_change=_on_field, args=args)
        unknown = [o for o in saved if o not in opts]  # old data or a renamed option: say what is not shown
        if unknown:
            _note(f"Saved earlier but not in the list, so not shown: {', '.join(unknown)}. "
                  "Change the choices above to save the list again.", bad=True)
    elif t == "s":
        opts = f["options"]
        st.selectbox(label, opts, index=opts.index(raw) if raw in opts else None, placeholder="Choose",
                     key=key, on_change=_on_field, args=args)
    elif t in scoring.DATE_TYPES:
        _date_field(form, q, f, raw, key)
    elif t in scoring.NUM_TYPES:
        n = scoring._num(raw) if raw else None
        if n is not None and not 0 <= n <= (100 if t == "p" else 10**15):
            # Saved before the current limits (or edited in the database): an out-of-range value would stop
            # the whole section with an error, so show the box empty and say why.
            _note(f"The saved value {n:g} is not allowed here. Enter it again.", bad=True)
            n = None
        if f.get("int"):
            st.number_input(label, min_value=0, max_value=10**15, step=1, value=None if n is None else int(n),
                            placeholder="Enter a whole number", key=key, on_change=_on_field, args=args)
        else:
            st.number_input(label, min_value=0.0, max_value=100.0 if t == "p" else 1e15, step=1.0,
                            value=n, format="%g", placeholder="Enter a number",
                            key=key, on_change=_on_field, args=args)
    else:
        placeholder = {"y": "2025-26", "yr": "2026", "pan": "AAATA1234A", "tan": "ABCD12345E",
                       "u": "https://", "em": "name@example.org"}.get(t, "")
        st.text_input(label, value=raw or "", max_chars=200, placeholder=placeholder,
                      key=key, on_change=_on_field, args=args)


def _card_head(code: str, state: tuple[str, str, str] | None, text: str) -> str:
    pill = f'<span class="qc-state {state[0]}"><i>{state[1]}</i>{state[2]}</span>' if state else ""
    return (f'<div class="qc-head"><span class="qc-code">{escape(code)}</span>{pill}</div>'
            f'<div class="qc-text">{escape(text)}</div>')


def question_card(form: str, q: dict, r: dict, number: int, highlight: bool) -> None:
    """One question: code and answer state, text, explanation, answer choice and (if needed) key details."""
    first = form == "first"
    a = answers(form).get(q["id"]) or {}
    key = f"q_{form}_{q['id']}"
    if r["locked"]:
        state = ("lock", "lock", "Not applicable" if r["status"] == "X" else
                 "Counted as No" if first else "Counted as not met")
    elif highlight and (not a.get("status") or r.get("needsLink") or r.get("needsReason") or r.get("conflict")):
        state = ("need", "error", "Needs an answer")
    elif r.get("needsLink"):  # First look "Yes" counts only with the link
        state = ("lock", "link", "Add the link")
    elif r.get("needsReason"):  # NA counts only with a reason
        state = ("lock", "edit_note", "Reason needed")
    elif a.get("status") and r.get("problems"):
        state = ("lock", "edit_note", "Details needed")
    elif a.get("status"):
        state = ("ok", "check_circle", "Answered")
    else:
        state = ("todo", "radio_button_unchecked", "Not answered")
    # First look: the coloured Yes/No already shows the state, so only a missing answer, a missing link
    # or a locked question gets a pill
    head = _card_head(f"Q{number}" if first else q["id"],
                      state if not first or state[0] in ("need", "lock") else None, q["text"])
    if state[0] == "need":  # red outline so the missing ones stand out when scrolling
        head += f"<style>.st-key-{key} {{ border-color: #f3a5ae !important; box-shadow: 0 0 0 3px rgba(220,60,61,.08) !important; }}</style>"

    with st.container(border=True, key=key):
        if first and r["locked"]:  # depends on question 1 (or 8) being Yes: no answer to give here
            st.html(head)
            st.warning(r["reason"] + ". Change that answer to answer this one.", icon=":material/lock:")
            return
        if first:  # short Yes/No questions: text left, answer right
            with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
                st.html(head, width="stretch")
                skey = f"{form}_{q['id']}_status"
                status = st.segmented_control(
                    "Answer", ["A", "N"], default=a.get("status") if a.get("status") in ("A", "N") else None,
                    format_func={"A": "Yes", "N": "No"}.get, key=skey, on_change=_on_status,
                    args=(form, q["id"], skey), label_visibility="collapsed", width="content")
            if q.get("linkLabel") and status == "A":
                lkey = f"{form}_{q['id']}_link"
                st.text_input(q["linkLabel"], value=a.get("link", ""), max_chars=500, key=lkey,
                              placeholder="https://", on_change=_on_text, args=(form, q["id"], "link", lkey),
                              help="Needed: a Yes counts only with the link.")
            return
        # Heading and "What this means" in one element (a native <details>, not st.expander): a section
        # has up to 51 cards, and every Streamlit element is extra work on each rerun.
        if q.get("meaning") or q.get("note"):
            body = (f"<p>{escape(q['meaning'])}</p>" if q.get("meaning") else "") + \
                   (f"<small>Rule or standard: {escape(q['note'])}</small>" if q.get("note") else "")
            head += f'<details class="qc-more"><summary><i>help</i>What this means</summary>{body}</details>'
        st.html(head)
        if r["locked"]:
            (st.info if r["status"] == "X" else st.warning)(r["reason"], icon=":material/lock:")
            return

        options = ["A", "N", "D"] + (["X"] if q.get("naAllowed") else [])
        skey = f"{form}_{q['id']}_status"
        status = st.segmented_control(
            "Answer", options, default=a.get("status") if a.get("status") in options else None,
            format_func=STATUS.get, key=skey, on_change=_on_status, args=(form, q["id"], skey),
            label_visibility="collapsed")

        if status == "X":
            nkey = f"{form}_{q['id']}_na"
            st.text_input("Why does this not apply?", value=a.get("naReason", ""), max_chars=300, key=nkey,
                          on_change=_on_text, args=(form, q["id"], "naReason", nkey),
                          placeholder="Needed: NA counts only with a reason")
        if form in PROOF_FORMS and status == "A":
            info = a.get("info") or {}
            fields = scoring.fields_for(q, profile())
            cols = st.columns(2)
            for i, f in enumerate(fields):
                with cols[i % 2]:
                    _field(form, q, f, info.get(f["key"], ""))
            share = scoring.beneficiary_share(q, info)
            if share and not share["over"]:
                st.caption(f"Share spent on beneficiaries: **{share['share']:.1f}%**")
            if r["problems"]:
                st.warning("Scores 0. " + ". ".join(p["msg"] for p in r["problems"]) + ".",
                           icon=":material/warning:")
        if form == "guided" and status in ("A", "D"):
            _uploads(q["id"])
        if r.get("conflict"):
            st.error(r["conflict"], icon=":material/error:")


# ---------- Expert-Guided Assessment: documents for a parameter ----------

def _on_upload(qid: str, key: str) -> None:
    """Keep each chosen file (on disk + a documents row), then empty the uploader for the next one."""
    files = st.session_state.get(key) or []
    uid, errors = user()["id"], []
    forget_assist()
    if (assist() or {}).get("status") != "accepted":  # closed meanwhile: no more uploads
        st.session_state[f"up_err_{qid}"] = "Uploads are closed. Your Expert-Guided request is no longer open."
        return
    have = db.documents(uid, "upload")
    room = guided.quota_problem(have, [f.size for f in files])
    if room:
        files, errors = [], [room]
    for f in files:
        name, data = guided.safe_name(f.name), f.getvalue()
        problem = guided.check_upload(name, data)
        if problem:
            errors.append(f"{name}: {problem}")
            continue
        stored = guided.save_file(data)
        try:
            db.document_add(uid, "upload", qid, name, len(data), stored, uid)
        except Exception:  # noqa: BLE001 - do not leave an orphan file behind
            guided.delete_file(stored)
            errors.append(f"{name}: the upload did not finish. Please try again.")
    st.session_state.pop("guided_docs", None)
    st.session_state[f"up_err_{qid}"] = " ".join(errors)
    st.session_state[f"up_n_{qid}"] = st.session_state.get(f"up_n_{qid}", 0) + 1  # a fresh, empty uploader


def _on_remove_doc(doc_id: int) -> None:
    uid = user()["id"]
    stored = db.document_delete(doc_id, uid, uid)
    if stored:
        guided.delete_file(stored)
    st.session_state.pop("guided_docs", None)


def doc_bytes(doc_id: int, owner_id: int) -> bytes:
    """A document's file, only if it belongs to owner_id (the caller passes the signed-in NGO, or the NGO an
    admin is looking at after checking the admin role)."""
    d = db.document_get(doc_id, owner_id)
    return guided.read_file(d["stored_name"]) if d else b""


def _uploads(qid: str) -> None:
    """Files already uploaded for this parameter, each with Download and Remove, then an uploader."""
    uid = user()["id"]
    for d in [d for d in guided_docs() if d["ref"] == qid]:
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.download_button(md(d["name"]), lambda i=d["id"]: doc_bytes(i, uid), file_name=d["name"],
                               icon=":material/description:", type="tertiary", on_click="ignore",
                               key=f"doc_{d['id']}")
            st.caption(guided.size_text(d["size"]), width="content")
            st.button("Remove", key=f"rm_doc_{d['id']}", type="tertiary", icon=":material/close:",
                      on_click=_on_remove_doc, args=(d["id"],))
    key = f"up_{qid}_{st.session_state.get(f'up_n_{qid}', 0)}"
    st.file_uploader("Upload documents", type=guided.UPLOAD_TYPES, accept_multiple_files=True, key=key,
                     max_upload_size=guided.MAX_BYTES // (1024 * 1024),
                     on_change=_on_upload, args=(qid, key),
                     help="You can choose several files. PDF, JPG, PNG, Word, Excel or PowerPoint, up to 10 MB each.")
    err = st.session_state.get(f"up_err_{qid}")
    if err:
        st.error(err, icon=":material/error:")
