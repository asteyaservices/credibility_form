"""Score dashboard: title band with the overall score, module bars, actions, and the gaps by module."""

from html import escape

import pandas as pd
import streamlit as st

import scoring
import ui
from questions import FIRST_LOOK

user = ui.user()
subs = ui.submissions()  # newest first
submitted = [k for k in ui.FORMS if any(s["form"] == k for s in subs)]

if not submitted:
    ui.page_header("Score dashboard", "No score yet",
                   "Your score and the list of gaps appear here as soon as you submit a form.")
    st.space("small")
    if st.button("Go to my forms", type="primary", icon=":material/arrow_forward:", icon_position="right"):
        st.switch_page("app_pages/home.py")
    st.stop()

if "result_pick" not in st.session_state or st.session_state.result_pick not in submitted:
    choice = st.session_state.get("form_choice")
    st.session_state.result_pick = choice if choice in submitted else submitted[0]
form = st.segmented_control("Form", submitted, format_func=lambda k: ui.FORMS[k]["name"],
                            key="result_pick", required=True, label_visibility="collapsed")
st.session_state.form_choice = form

history = [s for s in subs if s["form"] == form]
sub = history[0]
mods, gaps = ui.submission_detail(sub["id"])
overall = float(sub["overall"])
band_label = ui.BAND[sub["band"]][0]
prev = float(history[1]["overall"]) if len(history) > 1 else None

st.html("""<style>
  .rs-score { min-width: 300px; }
  .rs-score b { font-size: 2.6rem !important; letter-spacing: -0.02em; }
  .rs-delta { font-size: .8rem; font-weight: 600; margin-left: 6px; }
  .rs-delta.up { color: #0b6b22; } .rs-delta.down { color: #a01c2c; }
  .rs-row { display: grid; grid-template-columns: 34px minmax(140px, 1.2fr) 3fr 56px; gap: 14px; align-items: center;
    padding: 10px 4px; border-bottom: 1px solid #f2f0f9; }
  .rs-row:last-child { border-bottom: 0; }
  .rs-ic { width: 34px; height: 34px; border-radius: 10px; background: #efeafd; color: #452fa3;
    display: flex; align-items: center; justify-content: center; font-family: 'Material Symbols Rounded'; font-size: 19px; }
  .rs-name { font-weight: 600; color: #1c1a3a; font-size: .94rem; line-height: 1.3; }
  .rs-name small { display: block; font-weight: 400; color: #6b6890; font-size: .78rem; }
  .rs-track { height: 10px; border-radius: 99px; background: #eeeaf8; overflow: hidden; }
  .rs-track i { display: block; height: 100%; border-radius: 99px; }
  .rs-val { font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; color: #1c1a3a; text-align: right; }
  .rs-legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: .8rem; color: #5d5a77; margin-top: 10px; }
  .rs-legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 3px;
    margin-right: 6px; background: var(--c); }
  .gp { display: grid; grid-template-columns: 64px 1fr; gap: 14px; padding: 14px 2px; border-bottom: 1px solid #f2f0f9; }
  .gp:last-child { border-bottom: 0; }
  .gp-code { font-size: .74rem; font-weight: 700; letter-spacing: .05em; color: #452fa3; background: #efeafd;
    border-radius: 6px; padding: 3px 8px; height: fit-content; text-align: center; }
  .gp-text { color: #1c1a3a; font-size: .95rem; line-height: 1.5; }
  .gp-why { display: inline-flex; align-items: center; gap: 4px; margin-top: 6px; font-size: .78rem; font-weight: 600;
    border-radius: 999px; padding: 2px 10px; background: #f1eff8; color: #5d5a77; }
  .gp-why.proof { background: #fff1c7; color: #7a5300; }
  @media (max-width: 700px) { .rs-row { grid-template-columns: 34px 1fr 60px; row-gap: 8px; }
    .rs-ic { grid-row: 1 / 3; } .rs-name, .rs-val { grid-row: 1; } .rs-track { grid-column: 2 / 4; grid-row: 2; }
    .gp { grid-template-columns: 1fr; gap: 6px; } .gp-code { width: fit-content; } }
</style>""")

# ---------- Title band with the overall score ----------
delta = ""
if prev is not None:
    d = round(overall - prev, 1)
    delta = f'<span class="rs-delta {"up" if d >= 0 else "down"}">{"▲" if d >= 0 else "▼"} {abs(d):g} since last time</span>'
ui.page_header(
    f"Score dashboard · submitted {sub['submitted_at']:%d %b %Y, %H:%M}", f"{ui.FORMS[form]['name']} result",
    user["org_name"],
    f'<div class="pg-stat rs-score"><span>Overall score</span><b>{overall:g}%</b>'
    f'<span class="pg-pill {sub["band"]}">{escape(band_label)}</span>{delta}</div>'
    f'<div class="pg-stat"><span>Gaps found</span><b>{len(gaps)}</b><span>in {sub["questions"]} parameters</span></div>')

# ---------- Actions ----------
gaps_df = pd.DataFrame([{"Parameter": g["question_id"], "Module": ui.MODULE_NAME.get(g["module_id"] or "", ""),
                         "Text": ui.QUESTION_TEXT.get(g["question_id"], ""), "Reason": g["reason"]} for g in gaps])
st.space("small")
with st.container(horizontal=True):
    if st.button("Update answers", type="primary", icon=":material/edit_note:"):
        st.session_state.form_choice = form
        st.switch_page("app_pages/assessment.py")
    if gaps:
        st.download_button("Download gaps (CSV)", gaps_df.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{form}_gaps.csv", mime="text/csv", icon=":material/download:")

# ---------- Score by module ----------
if mods:
    rows, na = [], []
    for m in mods:
        if m["percent"] is None:
            na.append(m["module_name"])
            continue
        p = float(m["percent"])
        color = ui.BAND[scoring.band(p)][2]
        icon = ui.MODULE_ICON.get(m["module_id"], ":material/circle:").removeprefix(":material/").removesuffix(":")
        rows.append(f'<div class="rs-row"><div class="rs-ic">{icon}</div>'
                    f'<div class="rs-name">{escape(m["module_name"])}<small>{m["met"]} of {m["applicable"]} met</small></div>'
                    f'<div class="rs-track"><i style="width:{p:g}%;background:{color}"></i></div>'
                    f'<div class="rs-val">{p:.1f}%</div></div>')
    legend = "".join(f'<span style="--c:{c}">{escape(lbl)}</span>' for lbl, _, c in ui.BAND.values())
    with st.container(border=True, key="card_modules"):
        ui.section_title(":material/bar_chart:", "Score by module", f"{len(rows)} modules")
        st.html("".join(rows) + f'<div class="rs-legend">{legend}</div>')
        if na:
            st.caption("Not applicable to you: " + ", ".join(na))

# ---------- Gaps: one card per module ----------
st.space("small")
if not gaps:
    st.success("No gaps found. Every parameter you answered is met.", icon=":material/verified:")
proof = sum(1 for g in gaps if g["proof_failed"])
first_no = {q["id"]: i + 1 for i, q in enumerate(FIRST_LOOK)}
groups = [("", gaps)] if form == "first" else [
    (m["module_id"], [g for g in gaps if g["module_id"] == m["module_id"]]) for m in mods]
for mod_id, items in groups:
    if not items:
        continue
    with st.container(border=True, key=f"card_gaps_{mod_id or 'first'}"):
        if mod_id:
            ui.section_title(ui.MODULE_ICON[mod_id], ui.MODULE_NAME[mod_id],
                             f"{len(items)} gap{'s' if len(items) != 1 else ''}")
        else:
            ui.section_title(":material/flag:", "Gaps to fix", f"{len(items)} of {sub['questions']}")
        html = []
        for g in items:
            ref = f"Q{first_no[g['question_id']]}" if form == "first" else g["question_id"]
            why = (f'<span class="gp-why{" proof" if g["proof_failed"] else ""}">{escape(g["reason"])}</span>'
                   if g["reason"] else "")
            html.append(f'<div class="gp"><span class="gp-code">{escape(ref)}</span><div>'
                        f'<div class="gp-text">{escape(ui.QUESTION_TEXT.get(g["question_id"], g["question_id"]))}</div>'
                        f'{why}</div></div>')
        st.html("".join(html))
if proof:
    st.caption(f"{proof} gap{'s were' if proof != 1 else ' was'} marked Available, but the key information is missing, "
               "expired or does not match the parameter (shown in amber). Correct it and submit again to get the marks.")

if len(history) > 1:
    with st.expander(f"Past submissions ({len(history)})", icon=":material/history:"):
        st.dataframe(pd.DataFrame([{"Submitted": s["submitted_at"], "Score (%)": float(s["overall"]),
                                    "Gaps": s["gaps_count"]} for s in history]),
                     hide_index=True, alt="Past submissions of this form with score and number of gaps")

st.caption("This result is based only on what you entered. No document has been checked.")
