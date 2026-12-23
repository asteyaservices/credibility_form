"""Look of the Register and Sign in pages: fixed brand bar, hero, form card, footer.

The left side is static marketing content, so it is plain HTML (st.html) for exact layout.
The form side uses normal Streamlit widgets inside a keyed container (st-key-auth_card).
A few rules target Streamlit data-testids (stHeader, stAppViewContainer, stMainBlockContainer,
stTextInputRootElement, stBaseButton-primaryFormSubmit). They apply only on these two pages;
if a Streamlit upgrade renames one, that detail falls back to the normal theme.
"""

from __future__ import annotations

import base64
from datetime import date
from functools import cache
from html import escape

import streamlit as st

from ui import ASSETS, FORM_SIZE, FORMS
from ui import MISSION as _MISSION
from ui import OWNER as _OWNER

OWNER, MISSION = escape(_OWNER), escape(_MISSION)  # set from .env: escaped before going into HTML

# Short tile texts for the hero (the long descriptions live in ui.FORMS)
TILES = [
    ("travel_explore", FORMS["first"]["name"], FORM_SIZE["first"], "Your website and social media."),
    ("bolt", FORMS["quick"]["name"], FORM_SIZE["quick"], "Key parameters across all 8 dimensions."),
    ("fact_check", FORMS["detailed"]["name"], FORM_SIZE["detailed"], "The full check, with document details."),
]

_CSS = """<style>
  /* Page background: soft lavender glow top right, wave bottom left */
  [data-testid="stAppViewContainer"] {
    background:
      url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 800 400' preserveAspectRatio='none'%3E%3Cpath d='M0 120 C 180 60 330 190 520 250 C 640 290 720 330 800 400 L0 400 Z' fill='%23ebe6fb'/%3E%3Cpath d='M0 230 C 160 180 300 280 460 330 C 540 355 600 380 640 400 L0 400 Z' fill='%23e2dbfa'/%3E%3C/svg%3E") left bottom / 52vw 38vh no-repeat,
      radial-gradient(55% 55% at 100% 0%, #efeafd 0%, rgba(239,234,253,0) 70%),
      #f8f7fd;
  }
  /* No frosted header here: it sits above the brand bar and would blur it */
  [data-testid="stHeader"] { background: transparent; backdrop-filter: none; -webkit-backdrop-filter: none;
    border-bottom: 0; }
  [data-testid="stMainBlockContainer"] { padding-top: 5.6rem; padding-bottom: 1.5rem; max-width: 1440px; }

  /* Fixed brand bar */
  .ah-bar { position: fixed; top: 0; left: 0; right: 0; height: 84px; z-index: 999989;
    display: flex; align-items: center; justify-content: space-between; padding: 0 268px 0 56px; gap: 24px;
    background: rgba(248,247,253,.82); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
  .ah-brand { display: flex; align-items: center; gap: 14px; }
  .ah-brand img { width: 50px; height: 50px; }
  .ah-b1 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 1.45rem; color: #1c1a3a; line-height: 1.1; }
  .ah-b2 { font-size: .72rem; letter-spacing: .28em; color: #5d5a77; margin-top: 4px; }
  .ah-tag { display: flex; align-items: center; gap: 14px; font-size: .82rem; letter-spacing: .08em; color: #5d5a77;
    white-space: nowrap; }
  .ah-tag i { display: inline-block; width: 34px; height: 1.5px; background: #452fa3; }

  /* Hero */
  .ah { padding: 18px 12px 0 8px; }
  .ah-eyebrow { font-size: .74rem; letter-spacing: .32em; color: #8a84b3; font-weight: 500; }
  .ah-eyebrow b { font-weight: 500; margin: 0 .9em; }
  .ah h1 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; color: #1c1a3a;
    font-size: clamp(2.1rem, 3.3vw, 3.25rem); line-height: 1.1; letter-spacing: -0.025em; margin: 18px 0 16px; padding: 0; }
  .ah h1 span { color: #5132c4; }
  .ah-lead { font-size: 1.08rem; color: #4b4870; line-height: 1.6; margin: 0 0 26px; }
  .ah-tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .ah-tile { background: rgba(255,255,255,.78); border: 1px solid #e4def7; border-radius: 16px; padding: 18px 18px 20px;
    box-shadow: 0 6px 18px rgba(69,47,163,.05); }
  .ah-tile:first-child { background: #efeafd; }
  .ah-ic { width: 38px; height: 38px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, #5b3cc4, #9a5bd6); box-shadow: 0 6px 14px rgba(91,60,196,.28); margin-bottom: 14px; }
  .ah-ic span { font-family: 'Material Symbols Rounded'; font-size: 21px; color: #fff; line-height: 1; }
  .ah-name { font-weight: 600; font-size: 1.02rem; color: #1c1a3a; }
  .ah-size { font-size: .88rem; color: #5d5a77; margin: 2px 0 12px; }
  .ah-about { font-size: .84rem; color: #5d5a77; line-height: 1.5; }
  .ah-art { margin-top: 18px; max-width: 560px; }
  .ah-art img { width: 100%; height: auto; display: block; }

  /* Form card */
  .st-key-auth_card { background: #fff; border: 1px solid #ece8f8; border-radius: 24px; padding: 2rem 2.4rem 1.8rem;
    box-shadow: 0 2px 6px rgba(28,26,58,.04), 0 30px 70px rgba(69,47,163,.12); }
  .ah-ct { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 1.85rem; color: #1c1a3a;
    letter-spacing: -0.02em; line-height: 1.15; }
  .ah-cs { font-size: 1rem; color: #5d5a77; margin: 6px 0 4px; }
  .st-key-auth_card [data-testid="stTextInputRootElement"],
  .st-key-auth_card [data-testid="stTextInputRootElement"] input { background-color: #fff; }
  .st-key-auth_card [data-testid="stTextInputRootElement"] { min-height: 48px; border-radius: 10px; }
  .st-key-auth_card [data-testid="stBaseButton-primaryFormSubmit"] {
    min-height: 52px; border: 0; border-radius: 12px; font-weight: 600;
    background: linear-gradient(90deg, #452fa3 0%, #6a3fc4 60%, #9b54cf 100%);
    box-shadow: 0 10px 24px rgba(69,47,163,.25); }
  .st-key-auth_card [data-testid="stBaseButton-primaryFormSubmit"]:hover { filter: brightness(1.07); }

  /* Hide Streamlit's "Press Enter to submit form" hint and character counter (Enter still submits) */
  .st-key-auth_card [data-testid="InputInstructions"] { display: none; }

  /* "Already have an account? Sign in" under the card title */
  .st-key-auth_switch p { font-size: .98rem; }
  .st-key-auth_switch a p, .st-key-auth_switch a span { color: #452fa3; font-weight: 600; }

  /* Sign in / Create account button fixed in the top bar */
  .st-key-auth_topnav { position: fixed; top: 22px; right: 48px; z-index: 999991; width: auto !important; }
  .st-key-auth_topnav a { background: #fff; border: 1px solid #d6cff2; border-radius: 10px; padding: 6px 16px;
    box-shadow: 0 4px 12px rgba(69,47,163,.08); }
  .st-key-auth_topnav a:hover { border-color: #452fa3; }
  .st-key-auth_topnav a p, .st-key-auth_topnav a span { color: #452fa3; font-weight: 600; }

  /* Validation: red message under a field, and a summary above the button */
  .ah-err { display: flex; gap: 6px; align-items: flex-start; color: #c62f3a; font-size: .84rem; line-height: 1.35;
    margin-top: -8px; }
  .ah-err span { font-family: 'Material Symbols Rounded'; font-size: 17px; line-height: 1.1; }
  .ah-sum { display: flex; gap: 10px; align-items: center; background: #fff1f2; border: 1px solid #f6c3c9; color: #a01c2c;
    border-radius: 10px; padding: 10px 14px; font-size: .9rem; }
  .ah-sum span { font-family: 'Material Symbols Rounded'; font-size: 20px; }

  .ah-note { display: flex; gap: 16px; align-items: center; background: #f5f3fd; border-radius: 14px; padding: 16px 20px; }
  .ah-note span { font-family: 'Material Symbols Rounded'; font-size: 30px; color: #452fa3; line-height: 1; }
  .ah-note b { display: block; color: #2a2475; font-weight: 600; font-size: .92rem; }
  .ah-note small { color: #6b6890; font-size: .8rem; }

  .ah-mission { color: #b60a7f; font-weight: 600; font-size: .98rem; margin: 0 0 10px; }
  .ah-foot { display: flex; align-items: center; justify-content: center; gap: 22px; color: #6b6890; font-size: .82rem; margin-top: 10px; }
  .ah-foot i { width: 44px; height: 1px; background: #d9d3ef; }

  /* Short laptop screens: tighter card so the button and messages stay in view */
  @media (max-height: 720px) {
    [data-testid="stMainBlockContainer"] { padding-top: 5rem; }
    .st-key-auth_card { padding: 1.4rem 2.2rem 1.4rem; }
    .ah-ct { font-size: 1.55rem; }
    .st-key-auth_card [data-testid="stTextInputRootElement"] { min-height: 42px; }
    .st-key-auth_card [data-testid="stBaseButton-primaryFormSubmit"] { min-height: 46px; }
  }

  /* Room for the tagline and the top-right button side by side only on wide screens */
  @media (max-width: 1280px) { .ah-tag { display: none; } }

  @media (max-width: 1100px) {
    .ah { padding: 0; }
    .ah-tiles { grid-template-columns: 1fr; }
    .ah-art, .ah-tag { display: none; }
    .ah-bar { padding: 0 64px 0 20px; }
    .st-key-auth_topnav { right: 16px; }
  }

  /* Phones: short hero so the form is close to the top; tiles and tagline hidden */
  @media (max-width: 640px) {
    [data-testid="stMainBlockContainer"] { padding: 4.6rem 1rem 1rem; }
    .ah-bar { height: 64px; padding: 0 170px 0 16px; }
    .ah-brand { gap: 10px; }
    .ah-brand img { width: 36px; height: 36px; }
    .ah-b1 { font-size: 1.05rem; }
    .ah-b2 { display: none; }
    .st-key-auth_topnav { top: 13px; right: 12px; }
    .ah-eyebrow { display: none; }
    .ah h1 { font-size: 1.75rem; margin: 4px 0 8px; }
    .ah h1 br { display: none; }
    .ah-lead { font-size: .95rem; margin-bottom: 4px; }
    .ah-lead br, .ah-tiles { display: none; }
    .st-key-auth_card { padding: 1.4rem 1.2rem 1.2rem; border-radius: 18px; }
    .ah-ct { font-size: 1.5rem; }
  }
</style>"""

# Leaves, a document with a shield, and a "Higher credibility" chip (drawn in the brand violets)
_ART = """<svg viewBox="0 0 560 200" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
<defs>
  <linearGradient id="ahLeaf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#a596f2"/><stop offset="1" stop-color="#6a52d6"/></linearGradient>
  <linearGradient id="ahPaper" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#f1edfd"/></linearGradient>
  <linearGradient id="ahShield" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#bcaff6"/><stop offset="1" stop-color="#8b77ea"/></linearGradient>
</defs>
<ellipse cx="200" cy="196" rx="210" ry="12" fill="#e4ddfb"/>
<rect x="150" y="26" width="148" height="164" rx="12" fill="#e9e3fb" transform="rotate(-9 224 108)"/>
<g transform="rotate(-4 240 110)">
  <rect x="168" y="20" width="148" height="170" rx="12" fill="url(#ahPaper)" stroke="#e0d9f7"/>
  <rect x="186" y="38" width="18" height="18" rx="4" fill="#e4def8"/>
  <path d="M242 50 l30 11 v22 c0 20 -13 33 -30 40 c-17 -7 -30 -20 -30 -40 v-22 z" fill="url(#ahShield)"/>
  <path d="M230 84 l9 9 l17 -19" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
  <rect x="192" y="136" width="100" height="6" rx="3" fill="#e6e0f8"/>
  <rect x="192" y="150" width="82" height="6" rx="3" fill="#e6e0f8"/>
  <rect x="192" y="164" width="92" height="6" rx="3" fill="#e6e0f8"/>
</g>
<g fill="url(#ahLeaf)" opacity=".92">
  <path d="M0 0 C 16 -26 16 -58 0 -84 C -16 -58 -16 -26 0 0 Z" transform="translate(96 196) rotate(-34) scale(1.05)"/>
  <path d="M0 0 C 16 -26 16 -58 0 -84 C -16 -58 -16 -26 0 0 Z" transform="translate(100 196) rotate(-6) scale(1.35)"/>
  <path d="M0 0 C 16 -26 16 -58 0 -84 C -16 -58 -16 -26 0 0 Z" transform="translate(104 196) rotate(24) scale(1.12)"/>
  <path d="M0 0 C 16 -26 16 -58 0 -84 C -16 -58 -16 -26 0 0 Z" transform="translate(94 170) rotate(-62) scale(.78)"/>
  <path d="M0 0 C 16 -26 16 -58 0 -84 C -16 -58 -16 -26 0 0 Z" transform="translate(108 160) rotate(52) scale(.72)"/>
</g>
<g transform="translate(352 52)">
  <rect width="200" height="64" rx="12" fill="#ffffff" fill-opacity=".85" stroke="#e4def7"/>
  <polyline points="18,44 30,32 38,39 52,24" fill="none" stroke="#5b3cc4" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
  <polyline points="45,24 52,24 52,31" fill="none" stroke="#5b3cc4" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="66" y="29" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="12.5" font-weight="600" fill="#3d3868">Higher credibility</text>
  <text x="66" y="46" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="12" fill="#7a7598">Better opportunities</text>
</g>
</svg>"""


@cache
def _art_data_uri() -> str:
    # st.html strips inline <svg>, so the illustration goes in as an image
    return "data:image/svg+xml;base64," + base64.b64encode(_ART.encode()).decode()


@cache
def _lotus_data_uri() -> str:
    return "data:image/png;base64," + base64.b64encode((ASSETS / "asteya_lotus.png").read_bytes()).decode()


def page_chrome() -> None:
    """Page styles and the fixed Asteya Services bar (stays in place while the page scrolls)."""
    st.html(_CSS)
    st.html(f"""<div class="ah-bar">
      <div class="ah-brand"><img src="{_lotus_data_uri()}" alt="Asteya Services">
        <div><div class="ah-b1">Asteya Services</div><div class="ah-b2">NGO CREDIBILITY ASSESSMENT</div></div></div>
      <div class="ah-tag"><i></i>Stronger NGOs · Greater Impact</div>
    </div>""")


def hero() -> None:
    tiles = "".join(
        f'<div class="ah-tile"><div class="ah-ic"><span>{icon}</span></div><div class="ah-name">{name}</div>'
        f'<div class="ah-size">{size}</div><div class="ah-about">{about}</div></div>'
        for icon, name, size, about in TILES)
    st.html(f"""<div class="ah">
      <div class="ah-eyebrow">TRUST<b>·</b>TRANSPARENCY<b>·</b>IMPACT</div>
      <h1>Check how credible <br>your NGO looks, <br><span>on paper and online.</span></h1>
      <p class="ah-mission">{MISSION}</p>
      <p class="ah-lead">Register once with {OWNER} and choose how deep to go. <br>
        You see your score and gaps as soon as you submit, and can track your progress month by month.</p>
      <div class="ah-tiles">{tiles}</div>
      <div class="ah-art"><img src="{_art_data_uri()}" alt=""></div>
    </div>""")


def top_link(page: str, label: str, icon: str) -> None:
    """Sign in / Create account button, fixed in the top bar so it is always in view."""
    with st.container(key="auth_topnav"):
        st.page_link(page, label=label, icon=icon)


def card_heading(title: str, prompt: str, page: str, link_label: str) -> None:
    """Card title with the switch link right under it ("Already have an account? Sign in")."""
    st.html(f'<div class="ah-ct">{title}</div>')
    with st.container(key="auth_switch", horizontal=True, vertical_alignment="center", gap="small"):
        st.caption(prompt, width="content")
        st.page_link(page, label=link_label, icon=":material/arrow_forward:", icon_position="right")


def field_error(message: str | None) -> None:
    """Red message under a field (nothing when message is empty)."""
    if message:
        st.html(f'<div class="ah-err" role="alert"><span>error</span>{message}</div>')


def error_summary(count: int) -> None:
    if count:
        text = "Please fix the field marked in red." if count == 1 else f"Please fix the {count} fields marked in red."
        st.html(f'<div class="ah-sum" role="alert"><span>error</span>{text}</div>')


def mark_invalid(keys: list[str]) -> None:
    """Red outline on the widgets with these keys (Streamlit adds class st-key-<key> to each)."""
    if not keys:
        return
    inputs = ", ".join(f'.st-key-{k} [data-testid="stTextInputRootElement"]' for k in keys)
    boxes = ", ".join(f".st-key-{k}" for k in keys if k.endswith("consent"))
    css = f"{inputs} {{ border-color: #dc3c3d !important; box-shadow: 0 0 0 3px rgba(220,60,61,.12); }}"
    if boxes:
        css += f" {boxes} {{ background: #fff1f2; border: 1px solid #f6b3bc; border-radius: 10px; padding: 8px 10px; }}"
    st.html(f"<style>{css}</style>")


def privacy_note() -> None:
    st.html(f"""<div class="ah-note"><span>verified_user</span><div>
      <b>Your information is safe with us</b>
      <small>Only you and the {OWNER} team can see your answers. Your password is never stored in readable form.</small>
    </div></div>""")


def footer() -> None:
    st.html(f'<div class="ah-foot"><i></i>© {date.today().year} {OWNER} · Credibility Assessment<i></i></div>')
