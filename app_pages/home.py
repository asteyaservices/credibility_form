"""My forms: welcome hero with two stat cards, one card per form (status, progress or score), and a footer strip."""

import base64
from datetime import date
from html import escape

import streamlit as st

import ui

user = ui.user()
st.session_state.pop("admin_view", None)  # an admin back on their own pages: the dashboard is theirs again
started = ui.forms_started()
forms = ui.fill_forms()  # the three self-checks, plus Expert-Guided once Asteya accepts a request
latest = {}
for s in ui.submissions():  # newest first
    latest.setdefault(s["form"], s)

# Progress of forms in progress, from the answers (loaded once per session, reused by "Fill in")
progress = {}
for key in forms:
    if key in started and key not in latest:
        qs = ui.questions_for(key)
        r = ui.compute(key, ui.answers(key), ui.profile())
        progress[key] = (len(qs) - len(r["unanswered"]), len(qs))

# Band pill: background, text colour, icon
BAND_PILL = {"high": ("#d7f5dc", "#0b6b22", "verified"), "mid": ("#fff1c7", "#7a5300", "trending_flat"),
             "low": ("#ffe3e7", "#b0213a", "arrow_downward")}


def go(page: str, form: str) -> None:
    st.session_state.form_choice = form
    st.switch_page(page)


def ring(pct: float | None) -> str:
    """A score donut drawn with CSS (st.html strips inline SVG); pct None draws an empty ring with a dash."""
    fill = 0 if pct is None else max(pct, 0.5)
    txt = "–" if pct is None else f"{pct:g}%"
    return f'<div class="hm-ring" style="--p:{fill}%"><b>{txt}</b></div>'


# Decorative: cupped hands holding a heart above a group of people (brand lavender, no text)
ART_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 230" aria-hidden="true">
  <defs>
    <linearGradient id="ha" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b9a6f2"/><stop offset="1" stop-color="#8f74e3"/></linearGradient>
    <linearGradient id="hb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d4c7f8"/><stop offset="1" stop-color="#b3a0ef"/></linearGradient>
    <linearGradient id="hh" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#c3a8f5"/><stop offset="1" stop-color="#9467e0"/></linearGradient>
  </defs>
  <ellipse cx="130" cy="236" rx="150" ry="62" fill="#efe9fd"/>
  <g fill="url(#hb)">
    <circle cx="34" cy="150" r="13"/><path d="M10 200c0-22 11-36 24-36s24 14 24 36z"/>
    <circle cx="226" cy="150" r="13"/><path d="M202 200c0-22 11-36 24-36s24 14 24 36z"/>
  </g>
  <g fill="url(#ha)">
    <circle cx="74" cy="158" r="14"/><path d="M48 214c0-24 12-40 26-40s26 16 26 40z"/>
    <circle cx="186" cy="158" r="14"/><path d="M160 214c0-24 12-40 26-40s26 16 26 40z"/>
    <circle cx="130" cy="166" r="15"/><path d="M102 224c0-25 13-41 28-41s28 16 28 41z"/>
  </g>
  <g fill="url(#hb)">
    <path d="M124 150c-6-22-22-38-40-52-7-5-14 2-10 9l20 32c-9-3-17 2-15 9 3 8 18 10 45 10z"/>
    <path d="M136 150c6-22 22-38 40-52 7-5 14 2 10 9l-20 32c9-3 17 2 15 9-3 8-18 10-45 10z"/>
  </g>
  <path fill="url(#hh)" d="M130 112c-26-17-38-30-38-45 0-12 9-21 20-21 8 0 14 4 18 11 4-7 10-11 18-11 11 0 20 9 20 21 0 15-12 28-38 45z"/>
  <g fill="#a48be9">
    <path d="M130 4l3.5 9.5L143 17l-9.5 3.5L130 30l-3.5-9.5L117 17l9.5-3.5z"/>
    <path d="M62 36l2.5 6.5L71 45l-6.5 2.5L62 54l-2.5-6.5L53 45l6.5-2.5z"/>
    <path d="M206 38l2.5 6.5L215 47l-6.5 2.5L206 56l-2.5-6.5L197 47l6.5-2.5z"/>
  </g>
</svg>"""
ART = ('<img class="hm-art" alt="" src="data:image/svg+xml;base64,'
       + base64.b64encode(ART_SVG.encode()).decode() + '">')

st.html("""<style>
  .st-key-hm_hero { position: relative; overflow: hidden; border-radius: 24px; padding: 30px 34px 26px;
    border: 1px solid #ece6fa;
    background: radial-gradient(60% 90% at 88% 10%, #e6ddfc 0%, rgba(230,221,252,0) 70%),
                radial-gradient(120% 160% at 0% 0%, #ffffff 0%, #f6f2ff 55%, #f9f1fc 100%); }
  .hm-hi { font-size: .95rem; color: #4b4868; }
  .hm-hi b { color: #1c1a3a; font-weight: 700; }
  .hm-org { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 800; font-size: 2.7rem; color: #17133a;
    letter-spacing: -0.03em; line-height: 1.08; margin: 12px 0 8px; padding: 0; overflow-wrap: anywhere; }
  .hm-h2 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 2rem; color: #17133a;
    letter-spacing: -0.02em; line-height: 1.15; margin: 0 0 12px; padding: 0; }
  .hm-h2 em { font-style: normal; color: #5132c4; }
  .hm-lead { color: #4b4868; margin: 0; font-size: 1rem; line-height: 1.55; max-width: 30em; }
  .hm-accent { width: 64px; height: 4px; border-radius: 4px; margin-top: 18px;
    background: linear-gradient(90deg, #5132c4, #9b54cf); }

  [class*="st-key-hm_stat"] { background: #fff; border: 1px solid #ebe5f9; border-radius: 18px;
    box-shadow: 0 10px 28px rgba(69,47,163,.08); padding: 18px 20px; min-height: 142px; justify-content: center; }
  .hm-doc { font-family: 'Material Symbols Rounded'; font-size: 28px; color: #5132c4; line-height: 1; }
  .hm-big { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 800; font-size: 1.9rem; color: #17133a;
    line-height: 1.1; margin-top: 10px; }
  .hm-small { font-size: .9rem; color: #4b4868; }
  .hm-ring { width: 88px; height: 88px; border-radius: 50%; flex: none; display: flex; align-items: center;
    justify-content: center; background: conic-gradient(#5132c4 0, #9b54cf var(--p), #efeafd 0); }
  .hm-ring b { width: 68px; height: 68px; border-radius: 50%; background: #fff; display: flex; align-items: center;
    justify-content: center; font: 800 1.15rem 'Plus Jakarta Sans', sans-serif; color: #17133a; }
  .st-key-hm_stat_score { position: relative; transition: box-shadow .15s, border-color .15s; }
  .st-key-hm_stat_score:has(button) { cursor: pointer; }
  .st-key-hm_stat_score:has(button:hover) { border-color: #cfc3f3; box-shadow: 0 12px 32px rgba(69,47,163,.16); }
  .st-key-hm_stat_score [data-testid="stElementContainer"]:has(button) { position: absolute; inset: 0; margin: 0; z-index: 2; }
  .st-key-hm_stat_score button { width: 100%; height: 100%; opacity: 0; cursor: pointer; }
  .hm-sc { display: flex; align-items: center; gap: 14px; }
  .hm-sct { min-width: 0; }
  .hm-sct > b { display: flex; align-items: center; gap: 2px; margin-top: 4px; color: #1c1a3a; font-weight: 700;
    font-size: .98rem; line-height: 1.3; }
  .hm-sct > b i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 20px; color: #5132c4; }
  @media (max-width: 1300px) { .hm-ring { width: 72px; height: 72px; } .hm-ring b { width: 56px; height: 56px; font-size: .98rem; }
    [class*="st-key-hm_stat"] { padding: 16px 16px; } }
  .hm-art { width: 100%; max-width: 230px; display: block; margin-left: auto; }
  @media (max-width: 1100px) { .hm-art { display: none; } }

  .hm-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 18px; }
  .hm-ic { width: 52px; height: 52px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, #5b3cc4, #9a5bd6); box-shadow: 0 8px 18px rgba(91,60,196,.28); }
  .hm-ic span { font-family: 'Material Symbols Rounded'; font-size: 26px; color: #fff; line-height: 1; }
  .hm-pill { font-size: .8rem; font-weight: 600; border-radius: 999px; padding: 6px 12px; display: inline-flex;
    align-items: center; gap: 5px; }
  .hm-pill i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 16px; }
  .hm-pill.todo { background: #f1eff8; color: #4b4868; }
  .hm-pill.doing { background: #fff1c7; color: #7a5300; }
  .hm-pill.done { background: #dcf6e1; color: #0b6b22; }
  .hm-name { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 800; font-size: 1.35rem; color: #17133a;
    letter-spacing: -0.01em; }
  .hm-meta { font-size: .95rem; color: #5132c4; font-weight: 700; margin: 4px 0 10px; }
  .hm-desc { font-size: .93rem; color: #4b4868; line-height: 1.55; min-height: 3.1em; }
  .hm-status { margin-top: 18px; min-height: 64px; }
  .hm-bar { height: 8px; border-radius: 99px; background: #eeeaf8; overflow: hidden; }
  .hm-bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #452fa3, #9b54cf); }
  .hm-st { font-size: .86rem; color: #6b6890; margin-top: 10px; }
  .hm-score { display: flex; align-items: center; gap: 12px; }
  .hm-score b { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 800; font-size: 2rem; color: #17133a; line-height: 1; }
  [class*="st-key-card_home_"] { border-radius: 20px !important; border: 1px solid #ece8f8 !important;
    padding: 1.5rem 1.5rem 1.4rem; box-shadow: 0 2px 6px rgba(28,26,58,.04), 0 18px 44px rgba(69,47,163,.10); }
  [class*="st-key-card_home_"] button { min-height: 46px; border-radius: 12px; font-weight: 600; }
  .hm-gtop { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin-bottom: 12px; }

  .hm-foot { display: flex; align-items: center; gap: 20px; flex-wrap: wrap; background: #f3effd;
    border: 1px solid #ebe5f9; border-radius: 18px; padding: 18px 26px; }
  .hm-foot > i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 34px; color: #5132c4;
    padding-right: 20px; border-right: 1px solid #d9d1f3; }
  .hm-foot b { display: block; color: #1c1a3a; font-size: .95rem; }
  .hm-foot span { font-size: .84rem; color: #5d5a77; }
  .hm-foot small { margin-left: auto; font-size: .82rem; color: #4b4868; padding-left: 20px; border-left: 1px solid #d9d1f3; }
  @media (max-width: 760px) { .hm-org { font-size: 2.1rem; } .hm-h2 { font-size: 1.55rem; }
    .st-key-hm_hero { padding: 24px 20px 20px; }
    [class*="st-key-hm_stat"] { min-height: 0; }
    .hm-foot { gap: 12px; padding: 18px 20px; }
    .hm-foot > i { border-right: 0; padding-right: 0; }
    .hm-foot > div { flex: 1 1 200px; }
    .hm-foot small { margin-left: 0; padding-left: 0; border-left: 0; } }
</style>""")

# ---------- Hero: welcome, org name, two stat cards, illustration ----------
first = (user["name"].split() or ["there"])[0]
first = escape(first[:1].upper() + first[1:])
with st.container(key="hm_hero"):
    c_text, c_stats, c_art = st.columns([1.2, 1.4, 0.55], gap="medium", vertical_alignment="center")
    with c_text:
        st.html(f"""<div>
          <div class="hm-hi">{"Welcome back" if (started or latest) else "Welcome"}, <b>{first}</b> 👋</div>
          <h1 class="hm-org">{escape(user["org_name"])}</h1>
          <h2 class="hm-h2">Choose an <em>assessment</em> below.</h2>
          <p class="hm-lead">You can save your progress and come back at any time.</p>
          <div class="hm-accent"></div>
        </div>""")
    with c_stats:
        s_count, s_score = st.columns([0.85, 1.15], gap="small")
        with s_count, st.container(key="hm_stat_count", height="stretch"):
            st.html(f"""<div><span class="hm-doc">description</span>
              <div class="hm-big">{len(latest)} of {len(ui.FORMS)}</div>
              <div class="hm-small">assessments submitted</div></div>""")
        with s_score, st.container(key="hm_stat_score", height="stretch"):
            newest = max(latest.values(), key=lambda s: s["submitted_at"]) if latest else None
            if newest:
                name = escape(ui.FORMS[newest["form"]]["name"])
                text = f'<span class="hm-small">latest score</span><b>{name}<i>chevron_right</i></b>'
            else:
                text = '<span class="hm-small">No score yet. Submit an assessment to see one.</span>'
            st.html(f'<div class="hm-sc">{ring(float(newest["overall"]) if newest else None)}<div class="hm-sct">{text}</div></div>')
            # Invisible button stretched over the whole card (CSS below), so the card itself is the link
            if newest and st.button(f"Open the score dashboard for {ui.FORMS[newest['form']]['name']}",
                                    key="hm_latest"):
                go("app_pages/result.py", newest["form"])
    with c_art:
        st.html(ART)

# ---------- One card per form ----------
st.space("medium")
cols = st.columns(3, gap="medium")
for col, key in zip(cols, ui.SELF_FORMS):
    meta = ui.FORMS[key]
    sub = latest.get(key)
    icon = ui.FORM_ICON[key].removeprefix(":material/").removesuffix(":")
    if sub:
        pill = '<span class="hm-pill done"><i>check_circle</i>Submitted</span>'
        label, _, _ = ui.BAND[sub["band"]]
        bg, fg, ic = BAND_PILL[sub["band"]]
        status = (f'<div class="hm-score"><b>{float(sub["overall"]):g}%</b>'
                  f'<span class="hm-pill" style="background:{bg};color:{fg}"><i>{ic}</i>{escape(label)}</span></div>'
                  f'<div class="hm-st">Submitted on {sub["submitted_at"]:%d %b %Y}</div>')
        action = "Update score"
    elif key in progress:
        done, total = progress[key]
        pct = round(100 * done / total) if total else 0
        pill = '<span class="hm-pill doing"><i>pending</i>In progress</span>'
        status = (f'<div class="hm-bar"><i style="width:{pct}%"></i></div>'
                  f'<div class="hm-st">{done} of {total} answered · {pct}%</div>')
        action = "Continue"
    else:
        pill = '<span class="hm-pill todo">Not started</span>'
        status = ('<div class="hm-bar"><i style="width:0%"></i></div>'
                  '<div class="hm-st">Not started yet</div>')
        action = "Start"

    with col, st.container(border=True, key=f"card_home_{key}", height="stretch", gap="small"):
        st.html(f"""<div>
          <div class="hm-top"><div class="hm-ic"><span>{icon}</span></div>{pill}</div>
          <div class="hm-name">{meta["name"]}</div>
          <div class="hm-meta">{ui.FORM_SIZE[key]}</div>
          <div class="hm-desc">{escape(meta["short"])}</div>
          <div class="hm-status">{status}</div>
        </div>""")
        st.space("stretch")
        with st.container(horizontal=True, gap="small"):
            if st.button(action, key=f"go_{key}", type="primary", icon=":material/arrow_forward:",
                         icon_position="right", width="stretch"):
                go("app_pages/assessment.py", key)
            if sub and st.button("See result", key=f"see_{key}", icon=":material/insights:", width="stretch"):
                go("app_pages/result.py", key)

# ---------- Expert-Guided Assessment: one wide card ----------
st.space("medium")
a = ui.assist()
g_status = a["status"] if a else None
g_sub = latest.get("guided")
if g_status == "interested":
    pill = '<span class="hm-pill doing"><i>schedule</i>Interest sent</span>'
    status = f"Asteya will contact you about scope and fee. Sent on {a['asked_at']:%d %b %Y}."
elif g_status == "accepted" and g_sub:
    pill = '<span class="hm-pill done"><i>check_circle</i>Submitted</span>'
    status = f"Latest score {float(g_sub['overall']):g}%, submitted on {g_sub['submitted_at']:%d %b %Y}."
elif g_status == "accepted":
    done, total = progress.get("guided", (0, len(ui.questions_for("guided"))))
    pill = '<span class="hm-pill doing"><i>pending</i>Open</span>'
    status = f"Your request was accepted. {done} of {total} answered."
elif g_status == "closed":
    pill = '<span class="hm-pill todo">Closed</span>'
    status = "Your last engagement is closed. Your reports stay available."
else:
    pill = '<span class="hm-pill todo">Not started</span>'
    status = "Submit interest and choose a time for a first call."
with st.container(border=True, key="card_home_guided", gap="small"):
    c_text, c_btn = st.columns([2.2, 1], gap="medium", vertical_alignment="center")
    with c_text:
        st.html(f"""<div>
          <div class="hm-gtop"><div class="hm-ic"><span>support_agent</span></div>
            <div class="hm-name">{escape(ui.FORMS["guided"]["name"])}</div>{pill}</div>
          <div class="hm-desc">{escape(ui.FORMS["guided"]["about"])}</div>
          <div class="hm-st">{escape(status)}</div>
        </div>""")
    with c_btn:
        if g_status == "accepted":
            action = "Update score" if g_sub else ("Continue" if "guided" in progress else "Start")
            if st.button(action, key="go_guided", type="primary", icon=":material/arrow_forward:",
                         icon_position="right", width="stretch"):
                go("app_pages/assessment.py", "guided")
        if g_sub and st.button("See result", key="see_guided", icon=":material/insights:", width="stretch"):
            go("app_pages/result.py", "guided")
        label = {None: "Submit interest", "interested": "See request", "accepted": "Reports from Asteya",
                 "closed": "Reports and new request"}[g_status]
        if st.button(label, key="hm_guided", type="secondary" if g_status == "accepted" else "primary",
                     icon=":material/support_agent:", width="stretch"):
            st.switch_page("app_pages/guided.py")

# ---------- Footer strip ----------
st.space("medium")
st.html(f"""<div class="hm-foot"><i>verified_user</i>
  <div><b>Your answers are private to your account.</b>
  <span>Only you and the {escape(ui.OWNER)} team can see them.</span></div>
  <small>© {date.today().year} {escape(ui.OWNER)} · Credibility Assessment</small></div>""")
