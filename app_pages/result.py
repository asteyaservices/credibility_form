import altair as alt
import pandas as pd
import streamlit as st

import db
import scoring
import ui
from questions import FIRST_LOOK

user = ui.user()
subs = db.user_submissions(user["id"])  # newest first
submitted = [k for k in ui.FORMS if any(s["form"] == k for s in subs)]

if not submitted:
    st.title("Score dashboard")
    st.info("You have not submitted a form yet. Your score appears here after you submit.",
            icon=":material/info:")
    if st.button("Go to my forms", type="primary"):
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
mods = db.submission_modules(sub["id"])
gaps = db.submission_gaps(sub["id"])
overall = float(sub["overall"])
band_label, band_color, _ = ui.BAND[sub["band"]]

st.title(f"{ui.FORMS[form]['name']} result")
st.caption(f"{user['org_name']}, submitted {sub['submitted_at'].strftime('%d %b %Y, %H:%M')}")

# ---------- Score: big number left, module bars right (as in the preview) ----------
prev = float(history[1]["overall"]) if len(history) > 1 else None
score_col, mods_col = st.columns([1, 2.6], gap="large")
with score_col:
    ui.band_card("score_card", sub["band"])
    with st.container(border=True, key="score_card"):
        st.metric("Overall score", f"{overall:g}%", delta=None if prev is None else round(overall - prev, 1),
                  delta_description="since last time" if prev is not None else None)
        st.markdown(f"**{band_label}**")
        st.caption(f"{len(gaps)} gap{'s' if len(gaps) != 1 else ''} in {sub['questions']} parameters")

with mods_col:
    if mods:
        df = pd.DataFrame([{
            "Module": m["module_name"],
            "Score": None if m["percent"] is None else float(m["percent"]),
            "Met": f"{m['met']} of {m['applicable']}",
            "Band": "NA" if m["percent"] is None else ui.BAND[scoring.band(float(m["percent"]))][0],
        } for m in mods])
        colors = alt.Scale(domain=[v[0] for v in ui.BAND.values()], range=[v[2] for v in ui.BAND.values()])
        bars = alt.Chart(df.dropna(subset=["Score"])).encode(
            x=alt.X("Score:Q", scale=alt.Scale(domain=[0, 100]), title=None, axis=alt.Axis(labels=False, ticks=False)),
            y=alt.Y("Module:N", sort=list(df["Module"]), title=None, axis=alt.Axis(labelLimit=220)),
            tooltip=["Module", "Score", "Met"])
        track = alt.Chart(df.dropna(subset=["Score"])).mark_bar(color="#dfe3ec", cornerRadius=4, size=14).encode(
            x=alt.datum(100), y=alt.Y("Module:N", sort=list(df["Module"])))
        fill = bars.mark_bar(cornerRadius=4, size=14).encode(
            color=alt.Color("Band:N", scale=colors, legend=alt.Legend(orient="bottom", title=None)))
        labels = bars.mark_text(align="left", dx=6, fontWeight=600).encode(text=alt.Text("Score:Q", format=".1f"))
        st.altair_chart(alt.layer(track, fill, labels).properties(height=34 * len(df)),
                        alt="Score of each module, from 0 to 100 percent, coloured by band")
        na = df[df["Score"].isna()]["Module"].tolist()
        if na:
            st.caption("Not applicable to you: " + ", ".join(na))
    else:
        st.markdown(f"### You answered Yes to {sub['questions'] - len(gaps)} of {sub['questions']} questions.")
        st.markdown(":green-badge[90% or above] :orange-badge[75% to 89.9%] :red-badge[Below 75%]")

# ---------- Actions ----------
gaps_df = pd.DataFrame([{"Parameter": g["question_id"], "Module": ui.MODULE_NAME.get(g["module_id"] or "", ""),
                         "Text": ui.QUESTION_TEXT.get(g["question_id"], ""), "Reason": g["reason"]} for g in gaps])
with st.container(horizontal=True):
    if st.button("Update answers", type="primary", icon=":material/edit_note:"):
        st.session_state.form_choice = form
        st.switch_page("app_pages/assessment.py")
    if gaps:
        st.download_button("Download gaps (CSV)", gaps_df.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{form}_gaps.csv", mime="text/csv", icon=":material/download:")

# ---------- Gaps: one card per module, one row per gap ----------
st.space("small")
st.header(f"{len(gaps)} gap{'s' if len(gaps) != 1 else ''}" if gaps else "No gaps found")
proof = sum(1 for g in gaps if g["proof_failed"])
if proof:
    st.caption(f"{proof} of these {'was' if proof == 1 else 'were'} marked Available, but the key information is "
               "missing, expired or does not match the parameter. Correct it and submit again to get the marks.")

first_no = {q["id"]: i + 1 for i, q in enumerate(FIRST_LOOK)}
groups = [("", gaps)] if form == "first" else [
    (m["module_id"], [g for g in gaps if g["module_id"] == m["module_id"]]) for m in mods]
for mod_id, items in groups:
    if not items:
        continue
    if mod_id:
        st.subheader(f"{ui.MODULE_NAME[mod_id]} · {len(items)}", icon=ui.MODULE_ICON[mod_id])
    with st.container(border=True, gap="medium", key=f"card_gaps_{mod_id or 'first'}"):
        for g in items:
            ref = f"Q{first_no[g['question_id']]}" if form == "first" else g["question_id"]
            code, text = st.columns([1, 11], vertical_alignment="top")
            code.caption(ref)
            with text:
                st.markdown(ui.md(ui.QUESTION_TEXT.get(g["question_id"], g["question_id"])))
                if g["reason"]:
                    st.caption(g["reason"])

if len(history) > 1:
    with st.expander(f"Past submissions ({len(history)})"):
        st.dataframe(pd.DataFrame([{"Submitted": s["submitted_at"], "Score (%)": float(s["overall"]),
                                    "Gaps": s["gaps_count"]} for s in history]),
                     hide_index=True, alt="Past submissions of this form with score and number of gaps")

st.caption("This result is based only on what you entered. No document has been checked.")
