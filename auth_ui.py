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

import streamlit as st

from ui import ASSETS, FORM_SIZE

# Short tile texts for the hero (the long descriptions live in ui.FORMS)
TILES = [
    ("travel_explore", "First look", FORM_SIZE["first"], "A quick look at your website and social media."),
    ("bolt", "Quick diagnostic", FORM_SIZE["quick"], "Key checks across all 8 core areas."),
    ("fact_check", "Detailed diagnostic", FORM_SIZE["detailed"], "The full check, with document details."),
]

_CSS = """<style>
  /* Page background: soft lavender glow top right, wave bottom left */
  [data-testid="stAppViewContainer"] {
    background:
      url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 800 400' preserveAspectRatio='none'%3E%3Cpath d='M0 120 C 180 60 330 190 520 250 C 640 290 720 330 800 400 L0 400 Z' fill='%23ebe6fb'/%3E%3Cpath d='M0 230 C 160 180 300 280 460 330 C 540 355 600 380 640 400 L0 400 Z' fill='%23e2dbfa'/%3E%3C/svg%3E") left bottom / 52vw 38vh no-repeat,
      radial-gradient(55% 55% at 100% 0%, #efeafd 0%, rgba(239,234,253,0) 70%),
      #f8f7fd;
  }
  [data-testid="stHeader"] { background: transparent; }
  [data-testid="stMainBlockContainer"] { padding-top: 5.6rem; padding-bottom: 1.5rem; max-width: 1440px; }

  /* Fixed brand bar */
  .ah-bar { position: fixed; top: 0; left: 0; right: 0; height: 84px; z-index: 999989;
    display: flex; align-items: center; justify-content: space-between; padding: 0 84px 0 56px;
    background: transparent; backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
  .ah-brand { display: flex; align-items: center; gap: 14px; }
  .ah-brand img { width: 50px; height: 50px; }
  .ah-b1 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 1.45rem; color: #1c1a3a; line-height: 1.1; }
  .ah-b2 { font-size: .72rem; letter-spacing: .28em; color: #5d5a77; margin-top: 4px; }
  .ah-tag { display: flex; align-items: center; gap: 14px; font-size: .82rem; letter-spacing: .08em; color: #5d5a77; }
  .ah-tag i { display: inline-block; width: 34px; height: 1.5px; background: #452fa3; }

  /* Hero */
  .ah { padding: 0 12px 0 8px; }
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

  /* "Already have an account? Sign in" with a line on each side */
  .st-key-auth_switch::before, .st-key-auth_switch::after { content: ""; width: 40px; height: 1px; background: #e0dbf2; }

  .ah-note { display: flex; gap: 16px; align-items: center; background: #f5f3fd; border-radius: 14px; padding: 16px 20px; }
  .ah-note span { font-family: 'Material Symbols Rounded'; font-size: 30px; color: #452fa3; line-height: 1; }
  .ah-note b { display: block; color: #2a2475; font-weight: 600; font-size: .92rem; }
  .ah-note small { color: #6b6890; font-size: .8rem; }

  .ah-foot { display: flex; align-items: center; justify-content: center; gap: 22px; color: #6b6890; font-size: .82rem; margin-top: 10px; }
  .ah-foot i { width: 44px; height: 1px; background: #d9d3ef; }

  @media (max-width: 1100px) {
    .ah { padding: 0; }
    .ah-tiles { grid-template-columns: 1fr; }
    .ah-art, .ah-tag { display: none; }
    .ah-bar { padding: 0 64px 0 20px; }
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
      <h1>Check how credible<br>your NGO looks,<br><span>on paper and online.</span></h1>
      <p class="ah-lead">Register once, then use any of the three forms.<br>
        You see your score and gaps as soon as you submit.</p>
      <div class="ah-tiles">{tiles}</div>
      <div class="ah-art"><img src="{_art_data_uri()}" alt=""></div>
    </div>""")


def card_heading(title: str, subtitle: str) -> None:
    st.html(f'<div class="ah-ct">{title}</div><div class="ah-cs">{subtitle}</div>')


def privacy_note() -> None:
    st.html("""<div class="ah-note"><span>verified_user</span><div>
      <b>Your information is safe with us</b>
      <small>Only you and the Asteya Services team can see your answers. Your password is never stored in readable form.</small>
    </div></div>""")


def footer() -> None:
    st.html(f'<div class="ah-foot"><i></i>© {date.today().year} Asteya Services · NGO Credibility Assessment<i></i></div>')
