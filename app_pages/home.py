"""My forms: welcome band with a summary, one card per form (status, progress or score), and how it works."""

from html import escape

import streamlit as st

import ui

user = ui.user()
started = ui.forms_started()
latest = {}
for s in ui.submissions():  # newest first
    latest.setdefault(s["form"], s)

# Progress of forms in progress, from the answers (loaded once per session, reused by "Fill in")
progress = {}
for key in ui.FORMS:
    if key in started and key not in latest:
        qs = ui.questions_for(key)
        r = ui.compute(key, ui.answers(key), ui.profile())
        progress[key] = (len(qs) - len(r["unanswered"]), len(qs))

BAND_PILL = {"high": ("#d7f5dc", "#0b6b22"), "mid": ("#fff1c7", "#7a5300"), "low": ("#ffdde1", "#a01c2c")}

st.html("""<style>
  .hm-band { display: flex; align-items: center; justify-content: space-between; gap: 28px; flex-wrap: wrap;
    background: radial-gradient(120% 160% at 0% 0%, #ffffff 0%, #f1ecff 55%, #f8eefb 100%);
    border: 1px solid #ebe5f9; border-radius: 22px; padding: 26px 32px; }
  .hm-eyebrow { font-size: .74rem; letter-spacing: .28em; color: #7b72b8; font-weight: 600; }
  .hm-band h1 { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 2.05rem; color: #1c1a3a;
    letter-spacing: -0.02em; line-height: 1.15; margin: 8px 0 6px; padding: 0; }
  .hm-band p { color: #5d5a77; margin: 0; font-size: .98rem; }
  .hm-stats { display: flex; gap: 12px; }
  .hm-stat { background: #fff; border: 1px solid #e8e2f8; border-radius: 16px; padding: 14px 20px; min-width: 160px;
    box-shadow: 0 6px 18px rgba(69,47,163,.05); }
  .hm-stat b { display: block; font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.55rem; color: #2a1f7a; line-height: 1.2; }
  .hm-stat span { font-size: .8rem; color: #6b6890; }

  .hm-top { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
  .hm-ic { width: 44px; height: 44px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, #5b3cc4, #9a5bd6); box-shadow: 0 6px 14px rgba(91,60,196,.25); }
  .hm-ic span { font-family: 'Material Symbols Rounded'; font-size: 23px; color: #fff; line-height: 1; }
  .hm-pill { font-size: .76rem; font-weight: 600; border-radius: 999px; padding: 4px 10px; display: inline-flex;
    align-items: center; gap: 4px; }
  .hm-pill i { font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 15px; }
  .hm-pill.todo { background: #f1eff8; color: #5d5a77; }
  .hm-pill.doing { background: #fff1c7; color: #7a5300; }
  .hm-pill.done { background: #d7f5dc; color: #0b6b22; }
  .hm-name { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; font-size: 1.2rem; color: #1c1a3a; }
  .hm-meta { font-size: .86rem; color: #5132c4; font-weight: 600; margin: 2px 0 8px; }
  .hm-desc { font-size: .88rem; color: #5d5a77; line-height: 1.5; min-height: 2.7em; }
  .hm-status { margin-top: 16px; padding-top: 14px; border-top: 1px solid #f0edf8; min-height: 58px; }
  .hm-bar { height: 8px; border-radius: 99px; background: #eeeaf8; overflow: hidden; }
  .hm-bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #452fa3, #9b54cf); }
  .hm-st { font-size: .82rem; color: #6b6890; margin-top: 8px; }
  .hm-score { display: flex; align-items: center; gap: 10px; }
  .hm-score b { font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.7rem; color: #1c1a3a; line-height: 1; }
  .hm-score span { font-size: .76rem; font-weight: 600; border-radius: 999px; padding: 4px 10px; }

  .hm-steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
  .hm-step { display: flex; gap: 12px; align-items: flex-start; background: rgba(255,255,255,.7); border: 1px solid #ece8f8;
    border-radius: 14px; padding: 14px 16px; }
  .hm-step b { flex: none; width: 28px; height: 28px; border-radius: 50%; background: #efeafd; color: #452fa3;
    display: flex; align-items: center; justify-content: center; font-size: .85rem; }
  .hm-step div { font-size: .86rem; color: #5d5a77; line-height: 1.45; }
  .hm-step strong { display: block; color: #1c1a3a; font-weight: 600; }
  @media (max-width: 900px) { .hm-steps { grid-template-columns: 1fr; } .hm-stats { width: 100%; } }
</style>""")

# ---------- Welcome band with a short summary ----------
first_name = escape((user["name"].split() or ["there"])[0].upper())
if latest:
    newest = max(latest.values(), key=lambda s: s["submitted_at"])
    score_stat = (f'<b>{float(newest["overall"]):g}%</b>'
                  f'<span>latest score · {escape(ui.FORMS[newest["form"]]["name"])}</span>')
else:
    score_stat = '<b>–</b><span>no score yet</span>'
st.html(f"""<div class="hm-band">
  <div>
    <div class="hm-eyebrow">{"WELCOME BACK" if (started or latest) else "WELCOME"}, {first_name}</div>
    <h1>{escape(user["org_name"])}</h1>
    <p>Choose a form below. Your answers save as you go, so you can stop and come back any time.</p>
  </div>
  <div class="hm-stats">
    <div class="hm-stat"><b>{len(latest)} of {len(ui.FORMS)}</b><span>forms submitted</span></div>
    <div class="hm-stat">{score_stat}</div>
  </div>
</div>""")

# ---------- One card per form ----------
st.space("small")
cols = st.columns(3, gap="medium")
for col, (key, meta) in zip(cols, ui.FORMS.items()):
    sub = latest.get(key)
    icon = ui.FORM_ICON[key].removeprefix(":material/").removesuffix(":")
    if sub:
        pill = '<span class="hm-pill done"><i>check_circle</i>Submitted</span>'
        label, _, _ = ui.BAND[sub["band"]]
        bg, fg = BAND_PILL[sub["band"]]
        status = (f'<div class="hm-score"><b>{float(sub["overall"]):g}%</b>'
                  f'<span style="background:{bg};color:{fg}">{escape(label)}</span></div>'
                  f'<div class="hm-st">Submitted {sub["submitted_at"]:%d %b %Y}</div>')
        action = "Update answers"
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
                st.session_state.form_choice = key
                st.switch_page("app_pages/assessment.py")
            if sub and st.button("See result", key=f"see_{key}", icon=":material/insights:", width="stretch"):
                st.session_state.form_choice = key
                st.switch_page("app_pages/result.py")

# ---------- How it works ----------
st.space("small")
st.html("""<div class="hm-steps">
  <div class="hm-step"><b>1</b><div><strong>Pick a form</strong>Start with First look, or go straight to a diagnostic.</div></div>
  <div class="hm-step"><b>2</b><div><strong>Answer at your pace</strong>Every answer is saved as you go. Stop and come back any time.</div></div>
  <div class="hm-step"><b>3</b><div><strong>See your score</strong>Submit to get your score and a list of the gaps to fix.</div></div>
</div>""")
