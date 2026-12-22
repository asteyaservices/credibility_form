"""Shared UI helpers: form metadata, per-session answer store, question cards.

Every change a user makes is written to MySQL straight away (in widget callbacks),
so nothing is lost if they close the tab.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import streamlit as st

import db
import scoring
from questions import FIRST_LOOK, MODULES, QUESTIONS, QUICK_IDS

FORMS = {
    "first": {"name": "First look", "about": "10 questions on your website and social media."},
    "quick": {"name": "Quick diagnostic", "about": "A shorter check: 40 key parameters across all 8 modules."},
    "detailed": {"name": "Detailed diagnostic",
                 "about": "The full check. No uploads: you enter key details from each document, such as its number and date."},
}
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
MIN_DATE, MAX_DATE = date(1850, 1, 1), date(2100, 12, 31)


MODULE_ICON = {"C": ":material/gavel:", "F": ":material/account_balance:", "G": ":material/groups:",
               "H": ":material/badge:", "M": ":material/computer:", "L": ":material/flag:",
               "P": ":material/assignment:", "R": ":material/volunteer_activism:"}
FORM_ICON = {"first": ":material/travel_explore:", "quick": ":material/bolt:", "detailed": ":material/fact_check:"}


ASSETS = Path(__file__).resolve().parent / "assets"
LOTUS = str(ASSETS / "asteya_lotus.png")
LOGO = str(ASSETS / "asteya_logo.svg")
FORM_SIZE = {"first": "10 questions", "quick": "40 parameters", "detailed": "180 parameters"}


def style() -> None:
    """Brand surfaces the theme cannot set: white cards with soft shadows, the hero panel, tiles.

    Colours, fonts and radii come from .streamlit/config.toml. These rules only target classes that
    Streamlit generates from this app's own keys (st-key-card_*, st-key-hero, ...), not Streamlit's
    internal class names, so they survive Streamlit upgrades.
    """
    st.html("""<style>
      [class*="st-key-card_"] {
        background: #ffffff;
        box-shadow: 0 1px 2px rgba(28,26,58,.04), 0 8px 24px rgba(69,47,163,.06);
      }
      [class*="st-key-card_form_"] {
        border-radius: 18px;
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
    </style>""")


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


def profile_done(p: dict) -> bool:
    return all(p.get(k) not in (None, "") for k, _, _ in PROFILE_FIELDS)


def compute(form: str, ans: dict, prof: dict) -> dict:
    qs = questions_for(form)
    if form == "first":
        return scoring.evaluate_first(qs, ans)
    return scoring.evaluate(qs, MODULES, ans, prof, today(), proof=form == "detailed")


def _answer(form: str, qid: str) -> dict:
    return answers(form).setdefault(qid, {"status": None, "naReason": "", "link": "", "info": {}})


# ---------- Callbacks: update the session store and MySQL ----------

def _on_status(form: str, qid: str, key: str) -> None:
    a = _answer(form, qid)
    a["status"] = st.session_state[key]
    db.save_answer(user()["id"], form, qid, a)


def _on_text(form: str, qid: str, attr: str, key: str) -> None:
    a = _answer(form, qid)
    a[attr] = (st.session_state[key] or "").strip()
    db.save_answer(user()["id"], form, qid, a)


def _to_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float):
        return ("%f" % v).rstrip("0").rstrip(".")
    return str(v).strip()


def _on_field(form: str, qid: str, fkey: str, key: str, ftype: str) -> None:
    value = _to_text(st.session_state[key])
    if ftype in ("pan", "tan", "gst"):
        value = value.upper()
    _answer(form, qid)["info"][fkey] = value
    db.save_detail(user()["id"], form, qid, fkey, value)


def _on_none(form: str, qid: str, fkey: str, key: str) -> None:
    value = "none" if st.session_state[key] else ""
    _answer(form, qid)["info"][fkey] = value
    db.save_detail(user()["id"], form, qid, fkey, value)


# ---------- Rendering ----------

def _field(form: str, q: dict, f: dict, raw: str) -> None:
    key = f"{form}_{q['id']}_{f['key']}"
    t, label = f["type"], f["label"]
    args = (form, q["id"], f["key"], key, t)
    if t == "s":
        opts = f["options"]
        st.selectbox(label, opts, index=opts.index(raw) if raw in opts else None, placeholder="Choose",
                     key=key, on_change=_on_field, args=args)
    elif t in scoring.DATE_TYPES:
        none = t == "eo" and raw == "none"
        d = scoring._date(raw)
        st.date_input(label, value=None if none else d, min_value=MIN_DATE,
                      max_value=date.today() if t == "d" else MAX_DATE, format="DD/MM/YYYY",
                      disabled=none, key=key, on_change=_on_field, args=args)
        if t == "eo":
            st.checkbox("Does not expire", value=none, key=key + "_none", on_change=_on_none,
                        args=(form, q["id"], f["key"], key + "_none"))
    elif t in scoring.NUM_TYPES:
        n = scoring._num(raw) if raw else None
        if f.get("int"):
            st.number_input(label, min_value=0, step=1, value=None if n is None else int(n),
                            placeholder="Enter a whole number", key=key, on_change=_on_field, args=args)
        else:
            st.number_input(label, min_value=0.0, max_value=100.0 if t == "p" else None, step=1.0,
                            value=n, format="%g", placeholder="Enter a number",
                            key=key, on_change=_on_field, args=args)
    else:
        placeholder = {"y": "2025-26", "yr": "2026", "pan": "AAATA1234A", "tan": "ABCD12345E",
                       "u": "https://", "em": "name@example.org"}.get(t, "")
        st.text_input(label, value=raw or "", max_chars=200, placeholder=placeholder,
                      key=key, on_change=_on_field, args=args)


def question_card(form: str, q: dict, r: dict, number: int, highlight: bool) -> None:
    """One question: text, explanation, answer choice and (if needed) key details."""
    first = form == "first"
    a = answers(form).get(q["id"]) or {}
    with st.container(border=True, key=f"card_{form}_{q['id']}"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption(f"Question {number}" if first else q["id"])
            if highlight:
                st.badge("Needs an answer", icon=":material/error:", color="red")
        st.markdown(f"**{md(q['text'])}**")
        if not first and (q.get("meaning") or q.get("note")):
            with st.expander("What this means", icon=":material/help:"):
                if q.get("meaning"):
                    st.markdown(md(q["meaning"]))
                if q.get("note"):
                    st.caption(f"Rule or standard: {q['note']}")
        if r["locked"]:
            (st.info if r["status"] == "X" else st.warning)(r["reason"], icon=":material/lock:")
            return

        options = ["A", "N"] if first else ["A", "N", "D"] + (["X"] if q.get("naAllowed") else [])
        labels = {"A": "Yes", "N": "No"} if first else STATUS
        skey = f"{form}_{q['id']}_status"
        status = st.segmented_control(
            "Answer", options, default=a.get("status") if a.get("status") in options else None,
            format_func=labels.get, key=skey, on_change=_on_status, args=(form, q["id"], skey),
            label_visibility="collapsed")

        if first and q.get("linkLabel") and status == "A":
            lkey = f"{form}_{q['id']}_link"
            st.text_input(q["linkLabel"], value=a.get("link", ""), max_chars=500, key=lkey,
                          on_change=_on_text, args=(form, q["id"], "link", lkey))
        if not first and status == "X":
            nkey = f"{form}_{q['id']}_na"
            st.text_input("Why does this not apply?", value=a.get("naReason", ""), max_chars=300, key=nkey,
                          on_change=_on_text, args=(form, q["id"], "naReason", nkey))
        if form == "detailed" and status == "A":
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
                st.warning("Scores 0 until corrected: " + ". ".join(p["msg"] for p in r["problems"]) + ".",
                           icon=":material/warning:")
        if r.get("conflict"):
            st.error(r["conflict"], icon=":material/error:")
