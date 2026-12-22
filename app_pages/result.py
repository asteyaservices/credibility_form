"""Score dashboard: form switcher, then four tabs.

  Your result   written finding, score, Critical check, Backed by details, coverage, areas, strengths,
                top issues, readiness by purpose
  What to fix   main issues as cards, with "What if we fix this?" (a fragment, so ticking a box
                reruns only that part)
  1-year plan   Quick and Detailed only
  Progress      score over time and what changed since the last submission

Every number comes from results.py (plain functions over scoring.py). This page only displays them.
Projections run the engine on the copy of the answers saved with the submission; nothing is saved
except the plan (quarter, owner, progress), and only when a value changes.
"""

import json
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

import db
import results as R
import scoring
import ui

user = ui.user()  # always the signed-in person from the session, never from the page address
subs = ui.submissions()  # this user's submissions only, newest first
submitted = [k for k in ui.FORMS if any(s["form"] == k for s in subs)]
qp = st.query_params

CHART = {"high": "#0AAC23", "mid": "#FBB315", "low": "#DC3C3D"}  # bands and statuses only
NA_FILL = "#D9D9D9"
PAGE_SIZE = 20
STATUS_TEXT = {"A": "Available", "N": "Not Available", "D": "Applied-Draft", "X": "NA", None: "Not answered"}

# ---------- No submission yet ----------
if not submitted:
    ui.page_header("Score dashboard", "No score yet",
                   "Your result, the issues to fix and a plan to reach 90% appear here once you submit a form.")
    st.space("small")
    if st.button("Go to my forms", type="primary", icon=":material/arrow_forward:", icon_position="right"):
        st.switch_page("app_pages/home.py")
    st.stop()


def start_form(key: str) -> None:
    """Open a form (call from a button's return value, not from a callback)."""
    st.session_state.form_choice = key
    st.session_state.form_pick = key
    st.switch_page("app_pages/assessment.py")


# ---------- Form switcher (only forms this NGO has submitted; never mixed or averaged) ----------
if "result_pick" not in st.session_state or st.session_state.result_pick not in submitted:
    wanted = qp.get("form") or st.session_state.get("form_choice")
    st.session_state.result_pick = wanted if wanted in submitted else submitted[0]
with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    form = st.segmented_control("Form", submitted, format_func=lambda k: ui.FORMS[k]["name"],
                                key="result_pick", required=True, label_visibility="collapsed")
    for k in ui.FORMS:
        if k not in submitted and st.button(f"Start {ui.FORMS[k]['name']}", key=f"start_{k}", type="tertiary",
                                            icon=":material/add_circle:"):
            start_form(k)
st.session_state.form_choice = form

history = [s for s in subs if s["form"] == form]
sub = history[0]
if sub["user_id"] != user["id"]:  # ownership check on every load
    st.error("You do not have access to this result.", icon=":material/lock:")
    st.stop()
sid = sub["id"]
uid = user["id"]
qs = R.with_guidance(ui.questions_for(form))
q_by_id = {q["id"]: q for q in qs}
first = form == "first"

# The answers this submission was scored on. Older submissions (before copies were kept) use the
# current saved answers instead, and say so.
snap = ui.submission_snapshot(sid)
from_live = snap is None
if from_live:
    snap = {"answers": ui.answers(form), "profile": ui.profile(), "today": sub["submitted_at"].date().isoformat()}
snap_json = json.dumps({k: snap[k] for k in ("answers", "profile", "today")}, sort_keys=True, default=str)


# Private results are cached under the user ID and submission ID (st.cache_data is shared by all users).
@st.cache_data(max_entries=300, show_spinner="Working out your result…")
def analyse(user_id: int, sub_id: int, form: str, snap_json: str) -> dict:
    s = json.loads(snap_json)
    questions = R.with_guidance(ui.questions_for(form))
    base = R.run(form, questions, s)
    gap_list = R.gaps(form, questions, s, base)
    issue_list = R.issues(form, questions, s, base, gap_list)
    route = R.route_to_target(form, questions, s, gap_list, set())
    route_raw = R.project(form, questions, s, gap_list, route)[0]["raw"]
    return {"base": base, "gaps": gap_list, "issues": issue_list,
            "route": sorted(route), "route_ok": route_raw + scoring.EPS >= R.TARGET}


@st.cache_data(max_entries=2000, show_spinner=False)
def projection(user_id: int, sub_id: int, form: str, snap_json: str, fixed: tuple[str, ...]) -> tuple[dict, tuple[str, ...]]:
    """Projected result for the ticked gaps, and the ticks that still count."""
    a = analyse(user_id, sub_id, form, snap_json)
    result, kept, _ = R.project(form, R.with_guidance(ui.questions_for(form)), json.loads(snap_json), a["gaps"], set(fixed))
    return result, tuple(sorted(kept))


@st.cache_data(max_entries=500, show_spinner=False)
def plan_curve(user_id: int, sub_id: int, form: str, snap_json: str, quarter_items: tuple[tuple[str, int], ...]) -> list[float]:
    a = analyse(user_id, sub_id, form, snap_json)
    return R.plan_projection(form, R.with_guidance(ui.questions_for(form)), json.loads(snap_json), a["gaps"],
                             dict(quarter_items))


@st.cache_data(max_entries=300, show_spinner=False)
def previous_result(user_id: int, sub_id: int, form: str) -> dict | None:
    """The engine's result for an earlier submission of this user, from its saved copy (None if no copy)."""
    s = db.submission_snapshot(user_id, sub_id)
    return None if s is None else R.run(form, R.with_guidance(ui.questions_for(form)), s)


# ---------- Charts: built and validated by Altair once per data set, then drawn from the cached spec ----------
# (Altair checks every spec against the Vega-Lite schema, which is most of a rerun's time if done each click.)

def _area_chart(rows: list[dict]) -> alt.LayerChart:
    df = pd.DataFrame(rows)
    order = list(df["Area"])
    pick = alt.selection_point(name="pick", fields=["id"], on="click", clear="dblclick")
    # Area name above each bar (not as an axis label), so the bars keep the full width on a phone
    y = alt.Y("Area:N", sort=order, title=None, axis=None, scale=alt.Scale(paddingInner=0.55, paddingOuter=0.3))
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=4, yOffset=9).encode(
        x=alt.X("Score:Q", scale=alt.Scale(domain=[0, 100]), title="Score (%)",
                axis=alt.Axis(values=[0, 25, 50, 75, 90, 100], grid=False)), y=y,
        color=alt.Color("Band:N", legend=None, scale=alt.Scale(domain=["high", "mid", "low", "na"],
                                                               range=[CHART["high"], CHART["mid"], CHART["low"], NA_FILL])),
        opacity=alt.condition(pick, alt.value(1), alt.value(0.45)),
        tooltip=[alt.Tooltip("Area:N"), alt.Tooltip("Shown:N", title="Score"), alt.Tooltip("Range:N", title="Band")],
    ).add_params(pick)
    names = alt.Chart(df).mark_text(align="left", baseline="bottom", dy=-1, color="#1c1a3a", fontWeight=600,
                                    fontSize=12).encode(x=alt.datum(0), y=y, text="Area:N")
    text = alt.Chart(df).mark_text(align="right", baseline="bottom", dy=-1, color="#5d5a77", fontSize=12).encode(
        x=alt.datum(100), y=y, text="Shown:N")
    rules = alt.Chart(pd.DataFrame({"x": [75, 90]})).mark_rule(strokeDash=[4, 4], color="#1c1a3a", opacity=.5).encode(x="x:Q")
    return alt.layer(bars, rules, names, text).properties(height=50 + 46 * len(df))


def _line_chart(rows: list[dict], x_field: str, y_title: str, height: int, labels: bool, tip: list) -> alt.LayerChart:
    pts = pd.DataFrame(rows)
    x = alt.X(f"{x_field}:N", sort=None, title=None, axis=alt.Axis(labelAngle=0))
    y = alt.Y("Score:Q", scale=alt.Scale(domain=[0, 100]), title=y_title)
    line = alt.Chart(pts).mark_line(point=alt.OverlayMarkDef(size=70, filled=True), color="#452fa3", strokeWidth=3).encode(
        x=x, y=y, tooltip=tip)
    target = alt.Chart(pd.DataFrame({"y": [90]})).mark_rule(strokeDash=[6, 4], color="#1c1a3a", opacity=.6).encode(y="y:Q")
    layers = [target, line]
    if labels:
        layers.append(alt.Chart(pts).mark_text(dy=-14, fontWeight=600, color="#1c1a3a").encode(
            x=x, y=y, text=alt.Text("Score:Q", format=".1f")))
    return alt.layer(*layers).properties(height=height)


def _plan_chart(rows: list[dict]) -> alt.LayerChart:
    return _line_chart(rows, "When", "Projected score (%)", 240, True,
                       ["When", alt.Tooltip("Date:T", format="%d %b %Y"), alt.Tooltip("Score:Q", format=".1f")])


def _history_chart(rows: list[dict]) -> alt.LayerChart:
    return _line_chart(rows, "Label", "Score (%)", 220, False,
                       [alt.Tooltip("Submitted:T", format="%d %b %Y, %H:%M"), alt.Tooltip("Score:Q", format=".1f")])


CHARTS = {"area": _area_chart, "plan": _plan_chart, "history": _history_chart}


@st.cache_data(max_entries=1000, show_spinner=False)
def chart_spec(user_id: int, sub_id: int, kind: str, rows_json: str) -> dict:
    """Vega-Lite spec for one chart. Keyed by user and submission, like every private result."""
    return CHARTS[kind](json.loads(rows_json)).to_dict()


def draw(kind: str, rows: list[dict], **kwargs):
    return st.vega_lite_chart(spec=chart_spec(uid, sid, kind, json.dumps(rows, default=str)), **kwargs)


A = analyse(uid, sid, form, snap_json)
base, gap_list, issue_list = A["base"], A["gaps"], A["issues"]
gap_by_id = {g["id"]: g for g in gap_list}
gap_ids = set(gap_by_id)
area_list = R.areas(form, base)
area_names = {a["id"]: a["name"] for a in area_list}
now = base["raw"]
band = scoring.band(now)


def ck(gid: str) -> str:
    """Stable checkbox key: form, submission and parameter ID."""
    return f"pf_{form}_{sid}_{gid}"


# ---------- Page styles (kept small; colours and fonts live in .streamlit/config.toml) ----------
st.html(f"""<style>
  .sc-top {{ display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }}
  .sc-top b {{ font-family: 'Plus Jakarta Sans', sans-serif; font-size: 2.6rem; color: #1c1a3a; line-height: 1.05; }}
  .sc-proj {{ font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; color: #452fa3; font-size: 1.05rem; }}
  .sc {{ position: relative; height: 14px; border-radius: 99px; background: #eeeaf8; margin: 14px 0 4px; }}
  .sc i {{ position: absolute; top: 0; bottom: 0; border-radius: 99px; transition: width .25s, left .25s; }}
  .sc i.pj {{ opacity: .45; background-image: repeating-linear-gradient(135deg, rgba(255,255,255,.55) 0 4px, transparent 4px 8px); }}
  .sc u {{ position: absolute; top: -4px; bottom: -4px; width: 2px; background: #1c1a3a; opacity: .55; }}
  .sc-ticks {{ position: relative; height: 16px; font-size: .7rem; color: #6b6890; }}
  .sc-ticks span {{ position: absolute; transform: translateX(-50%); }}
  .facts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-top: 10px; }}
  .fact {{ border: 1px solid #ece8f8; border-radius: 12px; padding: 10px 12px; background: #fbfaff; }}
  .fact span {{ display: block; font-size: .75rem; color: #6b6890; text-transform: uppercase; letter-spacing: .06em; }}
  .fact b {{ font-size: .95rem; color: #1c1a3a; font-weight: 600; }}
  .fact.alert {{ background: #FFC7CE; border-color: #f3a6b1; }}
  .fact.alert b {{ color: #7d1622; }}
  .li {{ display: flex; gap: 10px; padding: 8px 0; border-bottom: 1px solid #f0edf8; align-items: baseline; }}
  .li:last-child {{ border-bottom: 0; }}
  .li .t {{ color: #1c1a3a; font-size: .92rem; line-height: 1.45; flex: 1; }}
  .li small {{ display: block; color: #6b6890; font-size: .78rem; }}
  .chip {{ font-size: .74rem; font-weight: 600; border-radius: 999px; padding: 2px 9px; background: #f1eff8; color: #3d3a58; white-space: nowrap; }}
  .chip.st-n {{ background: #FFC7CE; color: #7d1622; }} .chip.st-d {{ background: #FFEB9C; color: #5c4200; }}
  .chip.st-a {{ background: #C6EFCE; color: #0b5d1e; }} .chip.unset {{ background: transparent; border: 1px dashed #c9c3e3; color: #6b6890; }}
  .chip.act {{ background: #efeafd; color: #2a1f7a; }}
  .rd {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; }}
  .rd > div {{ border: 1px solid #ece8f8; border-radius: 14px; padding: 12px 14px; background: #fff; }}
  .rd b {{ display: block; font-family: 'Plus Jakarta Sans', sans-serif; color: #1c1a3a; }}
  .rd .n {{ font-size: 1.5rem; font-weight: 700; color: #2a1f7a; }}
  .rd small {{ color: #6b6890; font-size: .8rem; }}

  [data-testid="stLayoutWrapper"]:has(> .st-key-proj_bar) {{ position: sticky; top: 66px; z-index: 60; }}
  .st-key-proj_bar {{ background: rgba(255,255,255,.96); border: 1px solid #e4def7; border-radius: 14px;
    padding: 8px 10px 8px 16px; box-shadow: 0 8px 24px rgba(69,47,163,.10); }}
  .pb-now {{ font-size: .95rem; color: #1c1a3a; }} .pb-now b {{ font-family: 'Plus Jakarta Sans', sans-serif; }}
  .pb-note {{ font-size: .76rem; color: #6b6890; }}
  [class*="st-key-isrow_"], [class*="st-key-deprow_"] {{ flex-wrap: nowrap !important; }}
  [class*="st-key-isrow_"] > div:last-child, [class*="st-key-deprow_"] > div:last-child {{ min-width: 0; flex: 1 1 auto; }}
  [class*="st-key-isrow_"] label p, [class*="st-key-deprow_"] label p {{ white-space: nowrap; font-size: .85rem; }}
  .ih {{ display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-bottom: 6px; }}
  .ih .gain {{ margin-left: auto; font-family: 'Plus Jakarta Sans', sans-serif; font-weight: 700; color: #2a1f7a; font-size: .9rem; text-align: right; }}
  .ih .gain small {{ display: block; font-family: Inter, sans-serif; font-weight: 500; color: #6b6890; font-size: .74rem; }}
  .it {{ color: #1c1a3a; font-size: .96rem; line-height: 1.5; }}
  .hf {{ margin-top: 8px; background: #f7f5fe; border: 1px solid #e6e0f8; border-radius: 10px; padding: 8px 12px; }}
  .hf > b {{ display: block; font-size: .72rem; letter-spacing: .08em; text-transform: uppercase; color: #452fa3; }}
  .hf > span {{ display: block; font-weight: 600; color: #1c1a3a; font-size: .9rem; margin-top: 2px; }}
  .hf ul {{ margin: 4px 0 0; padding-left: 18px; }}
  .hf li {{ color: #3d3a58; font-size: .86rem; line-height: 1.5; }}
  .hf li.gk {{ color: #6b6890; font-size: .8rem; list-style: none; margin-left: -18px; margin-top: 4px; }}
  .ov {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px; margin-top: 8px; }}
  .ov div {{ border: 1px solid #ece8f8; border-radius: 12px; padding: 8px 12px; background: #fff; }}
  .ov b {{ font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.3rem; color: #2a1f7a; margin-right: 6px; }}
  .ov span {{ font-weight: 600; color: #1c1a3a; }} .ov small {{ display: block; color: #6b6890; font-size: .78rem; }}
  .note {{ display: inline-flex; gap: 6px; align-items: center; color: #5c4200; background: #fff6d8; border-radius: 8px;
    padding: 3px 8px; font-size: .78rem; font-weight: 600; margin-top: 6px; }}
  .held {{ color: #452fa3; font-size: .8rem; font-weight: 600; margin-top: 4px; }}
  .gd b {{ display: block; color: #1c1a3a; font-size: .84rem; margin-top: 8px; }}
  .gd p {{ margin: 2px 0 0; color: #3d3a58; font-size: .88rem; line-height: 1.5; }}
  .gd .unset {{ color: #6b6890; font-style: italic; }}

  .pl {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; }}
  .pl-col {{ background: #faf9fe; border: 1px solid #ece8f8; border-radius: 14px; padding: 12px; min-height: 90px; }}
  .pl-col h4 {{ margin: 0; font-family: 'Plus Jakarta Sans', sans-serif; font-size: .95rem; color: #1c1a3a; padding: 0; }}
  .pl-col small {{ display: block; color: #6b6890; font-size: .74rem; margin-bottom: 8px; }}
  .pl-items {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .pl-items span {{ font-size: .74rem; font-weight: 700; color: #452fa3; background: #efeafd; border-radius: 6px; padding: 2px 7px; }}
  .pl-items span.done {{ background: #C6EFCE; color: #0b5d1e; text-decoration: line-through; }}
  .pl-items span.doing {{ outline: 1.5px solid #8a74e0; }}
  .pl-empty {{ color: #8a84b3; font-size: .8rem; }}
  .say {{ font-size: .95rem; color: #1c1a3a; font-weight: 500; }}

  .nx {{ display: flex; gap: 18px; align-items: center; }}
  .nx i {{ font-style: normal; font-family: 'Material Symbols Rounded'; font-size: 26px; color: #fff; width: 52px; height: 52px;
    border-radius: 16px; background: linear-gradient(135deg, #5b3cc4, #9a5bd6); display: flex; align-items: center;
    justify-content: center; flex: none; }}
  .nx b {{ font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.15rem; color: #1c1a3a; }}
  .nx p {{ margin: 2px 0 0; color: #5d5a77; font-size: .92rem; }}

  @media (max-width: 900px) {{
    .pl {{ grid-template-columns: 1fr; }}
    [data-testid="stLayoutWrapper"]:has(> .st-key-proj_bar) {{ top: 60px; }}
  }}
  @media (max-width: 640px) {{
    [class*="st-key-isrow_"], [class*="st-key-deprow_"] {{ flex-wrap: wrap !important; }}
    [class*="st-key-isrow_"] > div:last-child, [class*="st-key-deprow_"] > div:last-child {{ flex: 1 1 100%; max-width: 100%; }}
    .ih .gain {{ margin-left: 0; text-align: left; }}
  }}
  @media (prefers-reduced-motion: reduce) {{ .sc i {{ transition: none; }} }}
</style>""")


def chip_prio(p: str | None) -> str:
    return f'<span class="chip">Priority: {escape(p)}</span>' if p else '<span class="chip unset">Priority: Not set</span>'


def chip_action(a: str | None) -> str:
    if not a:
        return ""
    name, hint = R.ACTIONS[a]
    return f'<span class="chip act" title="{escape(hint)}">{escape(name)} · {escape(hint)}</span>'


def fix_html(fix: dict) -> str:
    """The "How to fix" box: what is wrong, then the steps (notes on the rules last, lighter)."""
    items = "".join(f'<li class="gk">{escape(x)}</li>' if x.startswith("Good to know:") else f"<li>{escape(x)}</li>"
                    for x in fix["steps"])
    return f'<div class="hf"><b>How to fix</b><span>{escape(fix["headline"])}</span>{f"<ul>{items}</ul>" if items else ""}</div>'


def marks(v: float) -> str:
    return f"+{v:.1f} mark{'' if round(v, 1) == 1 else 's'}"


# ---------- Header ----------
ui.page_header(f"Score dashboard · submitted {sub['submitted_at']:%d %b %Y}", ui.FORMS[form]["name"], user["org_name"],
               f'<div class="pg-stat"><span>Overall score</span><b>{R.pct(now)}</b>'
               f'<span class="pg-pill {band}">{escape(R.BAND_RANGE[band])}</span></div>')
if from_live:
    st.caption("This submission was saved before the app kept a copy of the answers, so this page uses your "
               "current saved answers. Submit again to fix it to one date.")

tab_names = ["Your result", "What to fix"] + ([] if first else ["1-year plan"]) + ["Progress"]
tabs = dict(zip(tab_names, st.tabs(tab_names, key=f"tabs_{form}", on_change="rerun")))


# =====================================================================
# Tab 1: Your result
# =====================================================================
def tab_result() -> None:
    # Score bar with marks at 75 and 90, marks needed, Critical check, Backed by details, coverage
    check = R.critical_check(gap_list, qs)
    need = R.marks_needed(now)
    backed = R.backed_by_details(form, qs, snap, base)
    cov = R.coverage(form, qs, base)
    alert = check["known"] and bool(check["open"])
    with st.container(border=True, key="card_score"):
        ui.section_title(":material/speed:", "Score")
        st.html(f"""<div class="sc-top"><b>{R.pct(now)}</b><span class="pg-pill {band}">{escape(R.BAND_RANGE[band])}</span></div>
          <div class="sc" role="img" aria-label="Score {R.pct(now)} out of 100. Marks at 75 and 90.">
            <i style="left:0;width:{now:.2f}%;background:{CHART[band]}"></i><u style="left:75%"></u><u style="left:90%"></u></div>
          <div class="sc-ticks"><span style="left:0;transform:none">0</span><span style="left:75%">75</span><span style="left:90%">90</span></div>
          <div class="facts">
            <div class="fact"><span>To reach 90%</span><b>{'Reached' if not need else f'{need:g} marks still needed'}</b></div>
            <div class="fact{' alert' if alert else ''}" role="{'alert' if alert else 'note'}"><span>Critical check</span>
              <b>{escape(R.critical_text(check, now))}</b></div>
            {f'<div class="fact"><span>Backed by details</span><b>{backed["backed"]} of {backed["claimed"]} ({R.pct(backed["percent"])})</b></div>' if backed else ''}
            <div class="fact"><span>Coverage</span><b>{escape(R.coverage_text(form, cov))}</b></div>
          </div>""")
        if backed:
            st.caption("Backed by details: of the parameters you marked Available that ask for key information, "
                       "how many have complete, valid, unexpired details. It is not a check of documents.")
        late = [g["id"] for g in gap_list if g["late"]]
        if late:
            st.caption(f"Date timing in {', '.join(late)}: {R.LATE_NOTE}")

    # Areas, weakest first; click a bar for that area's strengths and issues
    with st.container(border=True, key="card_areas"):
        ui.section_title(":material/bar_chart:", "Score by area", "Weakest first",
                         "Click a bar, or choose an area below, to see its strengths and issues.")
        rows = [{"id": a["id"], "Area": a["name"], "Score": a["raw"] if a["raw"] is not None else 0.0,
                 "Shown": "Not applicable" if a["raw"] is None else f"{R.pct(a['raw'])} · {a['met']} / {a['applicable']}",
                 "Band": "na" if a["raw"] is None else scoring.band(a["raw"]),
                 "Range": "Not applicable" if a["raw"] is None else R.BAND_RANGE[scoring.band(a["raw"])],
                 "Met": "" if a["raw"] is None else f"{a['met']} / {a['applicable']}",
                 "order": -1 if a["raw"] is None else a["raw"]} for a in area_list]
        rows.sort(key=lambda r: (r["order"], r["Area"]))
        order = [r["Area"] for r in rows]
        pk = f"area_pick_{form}"

        def on_pick() -> None:
            event = st.session_state.get(f"area_chart_{form}") or {}
            sel = (event.get("selection") or {}).get("pick") or []
            st.session_state[pk] = sel[0]["id"] if sel else None

        draw("area", rows, on_select=on_pick, key=f"area_chart_{form}", selection_mode="pick",
             alt="Score by area, weakest first: " + "; ".join(f"{r['Area']} {r['Shown']}" for r in rows))
        st.pills("Area", [a["id"] for a in sorted(area_list, key=lambda a: order.index(a["name"]))], key=pk,
                 format_func=area_names.get, label_visibility="collapsed")
        chosen = st.session_state.get(pk)
        if chosen:
            a = next(x for x in area_list if x["id"] == chosen)
            if a["raw"] is None:
                st.info(f"{a['name']}: no parameter applies to you, so this area is not scored.", icon=":material/info:")
            else:
                c1, c2 = st.columns(2)
                good = R.strengths(form, qs, base, area=chosen, limit=8)
                bad = [i for i in issue_list if i["area"] == chosen]
                with c1:
                    st.markdown(f"**Strengths in {ui.md(a['name'])}** · {a['met']}")
                    st.html("".join(f'<div class="li"><span class="qc-code">{escape(s["id"])}</span><span class="t">{escape(s["text"])}</span></div>'
                                    for s in good) or '<div class="li"><span class="t">Nothing met here yet.</span></div>')
                with c2:
                    st.markdown(f"**Issues in {ui.md(a['name'])}** · {len(bad)}")
                    st.html("".join(f'<div class="li"><span class="qc-code">{escape(i["id"])}</span><span class="t">{escape(i["text"])}'
                                    f'<small>{escape(i["priority"] or "Priority not set")}'
                                    f'{" · holds back " + str(i["holds_back"]) + " other items" if i["holds_back"] else ""}</small></span></div>'
                                    for i in bad[:8]) or '<div class="li"><span class="t">No issues in this area.</span></div>')
                    if len(bad) > 8:
                        st.caption(f"And {len(bad) - 8} more in What to fix.")

    # What you do well / What matters most
    c1, c2 = st.columns(2)
    with c1, st.container(border=True, key="card_strengths", height="stretch"):
        ui.section_title(":material/thumb_up:", "What you do well")
        good = R.strengths(form, qs, base)
        st.html("".join(f'<div class="li"><span class="qc-code">{escape(s["id"])}</span><span class="t">{escape(s["text"])}'
                        f'<small>{escape(area_names[s["area"]])}</small></span></div>' for s in good)
                or '<div class="li"><span class="t">Nothing is in place yet. Start with the issues on the right.</span></div>')
    with c2, st.container(border=True, key="card_top", height="stretch"):
        ui.section_title(":material/priority_high:", "What matters most")
        top = issue_list[:3]
        st.html("".join(f'<div class="li"><span class="qc-code">{escape(i["id"])}</span><span class="t">{escape(i["text"])}'
                        f'<small>{escape(i["priority"] or "Priority not set")}'
                        f'{" · " + R.ACTIONS[i["action"]][0] if i["action"] else ""}'
                        f'{" · holds back " + str(i["holds_back"]) + " other items" if i["holds_back"] else ""}'
                        f'<br>{escape(gap_by_id[i["id"]]["fix"]["headline"])}</small></span></div>'
                        for i in top) or '<div class="li"><span class="t">No issues are open.</span></div>')
        if issue_list:
            st.button(f"See all {len(issue_list)} issues", key=f"see_all_{form}", icon=":material/arrow_forward:",
                      icon_position="right", type="tertiary",
                      on_click=lambda: st.session_state.__setitem__(f"tabs_{form}", "What to fix"))

    # Readiness by purpose (Quick and Detailed; approved rows only)
    ready = R.readiness(form, qs, base, snap["profile"])
    if ready:
        with st.container(border=True, key="card_ready"):
            ui.section_title(":material/fact_check:", "Readiness by purpose")
            cells = []
            for p in ready:
                crit = (f"{len(p['critical'])} Critical open" if p["critical"] else
                        ("No Critical items open" if R.has_priorities(qs) else ""))
                cells.append(f'<div><b>{escape(p["purpose"])}</b><span class="n">{p["in_place"]} of {p["total"]}</span>'
                             f'<small> in place</small>{f"<br><small>{escape(crit)}</small>" if crit else ""}</div>')
            st.html(f'<div class="rd">{"".join(cells)}</div>')
            st.caption(R.READINESS_NOTE)


# =====================================================================
# Tab 2: What to fix
# =====================================================================
FIX = f"fix_{form}_{sid}"
F_AREA, F_PRIO, F_ACT = f"f_area_{form}", f"f_prio_{form}", f"f_act_{form}"
if FIX not in st.session_state:  # seeded once from the page address, then checked by the engine
    wanted = [i for i in (qp.get("fix") or "").split(",") if i in gap_ids] if qp.get("form", form) == form else []
    st.session_state[FIX] = set(projection(uid, sid, form, snap_json, tuple(sorted(wanted)))[1])


def set_fixed(ids: set[str]) -> None:
    """Store the ticks (after the engine drops any that cannot count) and sync every checkbox."""
    kept = set(projection(uid, sid, form, snap_json, tuple(sorted(ids)))[1])
    st.session_state[FIX] = kept
    for gid in gap_ids:
        st.session_state[ck(gid)] = gid in kept


def on_tick(gid: str) -> None:
    ids = set(st.session_state[FIX])
    set_fixed(ids | {gid} if st.session_state[ck(gid)] else ids - {gid})


def suggest() -> None:
    set_fixed(R.route_to_target(form, qs, json.loads(snap_json), gap_list, set(st.session_state[FIX])))


def reset() -> None:
    set_fixed(set())


def update_answer(gid: str) -> None:
    """Open the form at this question (its section first, then scrolled to it)."""
    st.session_state.form_choice = form
    st.session_state.form_pick = form
    if not first:
        st.session_state[f"goto_{form}"] = gap_by_id[gid]["area"]
    st.session_state.focus_q = gid


@st.fragment
def tab_fix() -> None:
    kept = set(st.session_state[FIX])
    proj, kept_t = projection(uid, sid, form, snap_json, tuple(sorted(kept)))
    kept = set(kept_t)
    then = proj["raw"]
    if not issue_list:
        st.success("No issues are open. Everything that applies to you is in place.", icon=":material/verified:")
        return

    with st.container(key="proj_bar", horizontal=True, vertical_alignment="center", gap="small"):
        st.html(f"""<div aria-live="polite" aria-atomic="true">
          <div class="pb-now">Now <b>{R.pct(now)}</b> → Projected <b>{R.pct(then)}</b>
            · {len(kept)} fix{'es' if len(kept) != 1 else ''} chosen</div>
          <div class="pb-note">{escape(R.PROJECTION_NOTE)}</div></div>""", width="stretch")
        st.button("Suggest a route to 90%", icon=":material/route:", on_click=suggest, key=f"suggest_{form}",
                  disabled=then + scoring.EPS >= R.TARGET)
        st.button("Reset", icon=":material/restart_alt:", on_click=reset, key=f"reset_{form}", type="tertiary",
                  disabled=not kept)

    # Short report: how many issues, and what kind of work they need
    n_items = sum(1 + len(i["deps"]) for i in issue_list)
    with st.container(border=True, key="card_overview"):
        ui.section_title(":material/assignment:", "Summary of what to fix",
                         f"{len(issue_list)} issue{'s' if len(issue_list) != 1 else ''} · {n_items} item{'s' if n_items != 1 else ''}",
                         "Each issue below says what is wrong and the steps to fix it. Tick the ones you plan to fix "
                         "to see your projected score.")
        if not first:
            st.html('<div class="ov">' + "".join(
                f'<div><b>{o["count"]}</b><span>{escape(o["name"])}</span><small>{escape(o["hint"])}</small></div>'
                for o in R.fix_overview(issue_list)) + "</div>")

    # Filters: area, priority, action type
    prios = [p for p in R.PRIORITIES if any(i["priority"] == p for i in issue_list)]
    acts = [a for a in R.ACTIONS if any(i["action"] == a for i in issue_list)]
    with st.container(horizontal=True, gap="small", vertical_alignment="bottom"):
        st.selectbox("Area", [None] + [a for a in area_names if any(i["area"] == a for i in issue_list)], key=F_AREA,
                     width=230, format_func=lambda k: "All areas" if k is None else area_names[k])
        st.selectbox("Priority", [None] + prios + ["none"], key=F_PRIO, width=170,
                     format_func=lambda k: "All" if k is None else ("Not set" if k == "none" else k),
                     disabled=not prios, help=None if prios else "Priorities are not set for these parameters yet.")
        if not first:
            st.selectbox("Action type", [None] + acts, key=F_ACT, width=230,
                         format_func=lambda k: "All types" if k is None else f"{R.ACTIONS[k][0]} · {R.ACTIONS[k][1]}")
    f_area, f_prio, f_act = (st.session_state.get(k) for k in (F_AREA, F_PRIO, F_ACT))
    shown = [i for i in issue_list
             if (not f_area or i["area"] == f_area) and (not f_prio or (i["priority"] or "none") == f_prio)
             and (first or not f_act or i["action"] == f_act)]
    st.caption(f"{len(shown)} of {len(issue_list)} issues · sorted by priority, then marks"
               + ("" if prios else ". Priorities are not set yet, so the order is by marks."))

    limit = len(shown) if st.session_state.get(f"all_{form}_{sid}") else PAGE_SIZE
    for iss in shown[:limit]:
        gid, g = iss["id"], gap_by_id[iss["id"]]
        st.session_state.setdefault(ck(gid), gid in kept)
        gone = gid not in kept and proj["results"][gid]["status"] == "X"  # e.g. C30 once C29 is fixed
        with st.container(border=True, key=f"is_{form}_{gid}"):
            with st.container(horizontal=True, vertical_alignment="top", gap="medium", key=f"isrow_{form}_{gid}"):
                st.checkbox(f"Plan to fix {gid}", key=ck(gid), on_change=on_tick, args=(gid,), disabled=gone,
                            width="content")
                gain = marks(iss["gain"]) + (f'<small>{marks(iss["gain_all"])} with its {iss["holds_back"]} '
                                             f'dependent{"s" if iss["holds_back"] != 1 else ""} met too</small>'
                                             if iss["deps"] else "")
                notes = ""
                if gone:
                    notes += '<div class="note">Does not apply once your chosen fixes are made</div>'
                st.html(f"""<div class="ih"><span class="qc-code">{escape(gid)}</span>
                    <span class="chip">{escape(area_names[iss["area"]])}</span>{chip_prio(iss["priority"])}
                    {chip_action(iss["action"])}<span class="gain">{gain}</span></div>
                  <div class="it">{escape(iss["text"])}</div>
                  {fix_html(g["fix"])}
                  {f'<div class="held">Holds back {iss["holds_back"]} other item{"s" if iss["holds_back"] != 1 else ""}</div>' if iss["deps"] else ''}
                  {notes}""", width="stretch")
            title = "More detail" + (f", and its {len(iss['deps'])} dependents" if iss["deps"] else "")
            with st.expander(title, icon=":material/menu_book:"):
                def part(name: str, body: str) -> str:
                    return f"<b>{name}</b><p>{escape(body)}</p>" if body else f'<b>{name}</b><p class="unset">Not set</p>'
                st.html('<div class="gd">' + part("What it means", g["meaning"]) + part("Evidence needed", g["evidence"])
                        + part("Immediate step", g["step"]) + "</div>")
                if iss["deps"]:
                    st.markdown(f"**Dependents** · they count once {gid} is met, and can be ticked after it")
                for did in iss["deps"]:
                    d = gap_by_id[did]
                    st.session_state.setdefault(ck(did), did in kept)
                    block = R.blocked_by(d, gap_ids, kept)
                    d_gone = did not in kept and not block and proj["results"][did]["status"] == "X"
                    with st.container(horizontal=True, vertical_alignment="top", gap="medium", key=f"deprow_{form}_{did}"):
                        st.checkbox(f"Plan to fix {did}", key=ck(did), on_change=on_tick, args=(did,),
                                    disabled=bool(block or d_gone), width="content",
                                    help=f"Tick {block} first" if block else None)
                        st.html(f"""<div class="ih"><span class="qc-code">{escape(did)}</span>{chip_prio(d["priority"])}
                            {chip_action(d["action"])}</div><div class="it">{escape(d["text"])}</div>
                            {f'<div class="note">Tick {escape(block)} first</div>' if block else ''}
                            {fix_html(d["fix"])}""", width="stretch")
                if st.button("Update this answer", key=f"upd_{form}_{gid}", icon=":material/edit_note:",
                             on_click=update_answer, args=(gid,)):
                    st.switch_page("app_pages/assessment.py")
    if not shown:
        st.info("No issues match these filters.", icon=":material/filter_alt_off:")
    elif len(shown) > limit:
        st.button(f"Show all {len(shown)} issues", key=f"show_all_{form}", icon=":material/expand_more:",
                  on_click=lambda: st.session_state.__setitem__(f"all_{form}_{sid}", True))

    # Keep the view in the page address (form, ticked gaps, filters); IDs in it are always re-checked
    params = {"form": form}
    if kept:
        params["fix"] = ",".join(sorted(kept))
    if dict(qp) != params:
        qp.from_dict(params)


# =====================================================================
# Tab 3: 1-year plan (Quick and Detailed)
# =====================================================================
plan_key = f"plan_{form}"
if plan_key not in st.session_state:
    st.session_state[plan_key] = db.load_plan(uid, form)
plan = st.session_state[plan_key]
qtrs = R.quarters(sub["submitted_at"].date())
QLABEL = {0: "Unplanned", **{k + 1: f"Q{k + 1} · {a:%d %b %Y} to {b:%d %b %Y}" for k, (a, b) in enumerate(qtrs)}}


def plan_row(gid: str) -> dict:
    return plan.get(gid) or {"quarter": R.default_quarter(gap_by_id[gid]), "owner": "", "progress": "not_started"}


def tab_plan() -> None:
    if not gap_list:
        st.success("Nothing to plan: no issues are open.", icon=":material/verified:")
        return
    ed_key, order_key, tbl_key = f"plan_editor_{form}_{sid}", f"plan_order_{form}_{sid}", f"plan_table_{form}_{sid}"
    if order_key not in st.session_state:  # fixed row order, so the editor's edits map to the right gap
        st.session_state[order_key] = [g["id"] for g in sorted(gap_list, key=lambda g: (plan_row(g["id"])["quarter"] or 9,
                                                                                        R.gap_order(g)))]
    row_ids = st.session_state[order_key]
    q_by_label = {v: k for k, v in QLABEL.items()}
    p_by_label = {v: k for k, v in R.PROGRESS.items()}

    def save_plan_edits() -> None:
        for idx, change in st.session_state[ed_key]["edited_rows"].items():
            gid = row_ids[int(idx)]
            row = dict(plan_row(gid))
            if "Quarter" in change:
                row["quarter"] = q_by_label.get(change["Quarter"], 0)
            if "Owner" in change:
                row["owner"] = (change["Owner"] or "").strip()[:100]
            if "Progress" in change:
                row["progress"] = p_by_label.get(change["Progress"], "not_started")
            if row != plan_row(gid):  # save only what changed
                db.save_plan_item(uid, form, gid, row["quarter"], row["owner"], row["progress"])
                plan[gid] = row

    with st.container(border=True, key="card_plan"):
        ui.section_title(":material/event_note:", "1-year plan", f"{qtrs[0][0]:%d %b %Y} to {qtrs[3][1]:%d %b %Y}",
                         "Quarters count from your submission date. Critical starts in Q1, High in Q2, Medium in Q3, "
                         "Low in Q4; items with no priority start as Unplanned.")
        quarter_items = tuple(sorted((g["id"], plan_row(g["id"])["quarter"]) for g in gap_list))
        curve = plan_curve(uid, sid, form, snap_json, quarter_items)
        st.html(f'<div class="say" aria-live="polite">{escape(R.plan_sentence(now, curve, qtrs))}</div>')
        pts = [{"When": w, "Date": d, "Score": v} for w, d, v in zip(
            ["Now"] + [f"End of Q{k + 1}" for k in range(4)], [qtrs[0][0]] + [b for _, b in qtrs],
            [scoring.round1(now)] + [scoring.round1(v) for v in curve])]
        draw("plan", pts, alt="Projected score at the end of each quarter, with the 90% target line. "
                              + "; ".join(f"{r['When']}: {r['Score']:.1f}%" for r in pts))
        cols = []
        for k in range(5):
            items = [g for g in sorted(gap_list, key=R.gap_order) if plan_row(g["id"])["quarter"] == k]
            chips = "".join(f'<span class="{ {"done": "done", "in_progress": "doing"}.get(plan_row(g["id"])["progress"], "") }" '
                            f'title="{escape(g["text"])}">{escape(g["id"])}</span>' for g in items)
            head = "Unplanned" if k == 0 else f"Q{k}"
            when = "No quarter chosen" if k == 0 else f"{qtrs[k - 1][0]:%d %b %Y} to {qtrs[k - 1][1]:%d %b %Y}"
            cols.append(f'<div class="pl-col"><h4>{head} · {len(items)}</h4><small>{when}</small>'
                        f'<div class="pl-items">{chips or "<span class=pl-empty>Nothing planned</span>"}</div></div>')
        st.html(f'<div class="pl">{"".join(cols)}</div>')

        st.markdown("**Move items, set an owner and track progress**")
        if tbl_key not in st.session_state:
            st.session_state[tbl_key] = pd.DataFrame([{
                "ID": gid, "Parameter": gap_by_id[gid]["text"], "Area": area_names[gap_by_id[gid]["area"]],
                "Priority": gap_by_id[gid]["priority"] or "Not set",
                "Quarter": QLABEL[plan_row(gid)["quarter"]], "Owner": plan_row(gid)["owner"],
                "Progress": R.PROGRESS[plan_row(gid)["progress"]]} for gid in row_ids])
        table = st.session_state[tbl_key]
        st.data_editor(
            table, key=ed_key, on_change=save_plan_edits, hide_index=True, height=min(420, 38 + 35 * len(table)),
            disabled=["ID", "Parameter", "Area", "Priority"],
            column_config={
                "ID": st.column_config.TextColumn(width="small"),
                "Parameter": st.column_config.TextColumn(width="large"),
                "Quarter": st.column_config.SelectboxColumn("Move to", options=list(QLABEL.values()), required=True, width="medium"),
                "Owner": st.column_config.TextColumn("Owner", max_chars=100, width="small"),
                "Progress": st.column_config.SelectboxColumn(options=list(R.PROGRESS.values()), required=True, width="small"),
            })
        st.caption("Marking an item Done does not change the score. Update the answer and submit again to get the marks.")


# =====================================================================
# Tab 4: Progress
# =====================================================================
def tab_progress() -> None:
    if len(history) < 2:
        st.info("Your progress appears here once you have submitted this form twice. Update your answers and "
                "submit again to see what changed.", icon=":material/timeline:")
        return
    with st.container(border=True, key="card_progress"):
        ui.section_title(":material/timeline:", "Score over time", f"{len(history)} submissions")
        hist = [{"Submitted": h["submitted_at"], "Score": float(h["overall"]),
                 "Label": f"#{i + 1} · {h['submitted_at']:%d %b %Y}"} for i, h in enumerate(reversed(history))]
        # one point per submission, in order (two on the same day stay apart)
        draw("history", hist, alt="Score of each submission of this form: "
                                  + "; ".join(f"{r['Submitted']:%d %b %Y}: {r['Score']:.1f}%" for r in hist))
    prev_sub = history[1]
    with st.container(border=True, key="card_changes"):
        ui.section_title(":material/compare_arrows:", "What changed", f"since {prev_sub['submitted_at']:%d %b %Y}")
        prev = previous_result(uid, prev_sub["id"], form)
        if prev is None:
            st.caption("The earlier submission was saved before the app kept a copy of the answers, so what changed "
                       "cannot be listed. It will be from your next submission on.")
            return
        ch = R.changes(prev, base)
        cols = st.columns(3)
        for col, (key, name) in zip(cols, (("newly_met", "Newly met"), ("newly_missed", "Newly missed"),
                                           ("still_open", "Still open"))):
            with col:
                ids = ch[key]
                st.metric(name, len(ids))
                if ids:
                    with st.expander(f"Show {len(ids)}"):
                        st.html("".join(f'<div class="li"><span class="qc-code">{escape(i)}</span>'
                                        f'<span class="t">{escape(q_by_id[i]["text"])}</span></div>' for i in ids if i in q_by_id))


# ---------- Render the open tab only ----------
if tabs["Your result"].open:
    with tabs["Your result"]:
        tab_result()
if tabs["What to fix"].open:
    with tabs["What to fix"]:
        tab_fix()
if not first and tabs["1-year plan"].open:
    with tabs["1-year plan"]:
        tab_plan()
if tabs["Progress"].open:
    with tabs["Progress"]:
        tab_progress()


# =====================================================================
# Actions: update answers, CSV, HTML report, First look invitation, all answers
# =====================================================================
def csv_bytes() -> bytes:
    rows = R.csv_rows(form, issue_list, gap_list, area_names, plan, QLABEL)
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig")


INVITE = ("Go deeper with the Quick diagnostic: First look covers only your website and social media. The Quick "
          "diagnostic checks 40 key parameters across all 8 areas, from compliance to fundraising.")


def report_bytes() -> bytes:
    plan_rows = None
    if not first:
        plan_rows = [{"quarter": QLABEL[plan_row(g["id"])["quarter"]], "id": g["id"], "text": g["text"],
                      "owner": plan_row(g["id"])["owner"], "progress": R.PROGRESS[plan_row(g["id"])["progress"]]}
                     for g in sorted(gap_list, key=lambda g: (plan_row(g["id"])["quarter"] or 9, R.gap_order(g)))]
    backed = R.backed_by_details(form, qs, snap, base)
    ctx = {
        "org": user["org_name"], "form_name": ui.FORMS[form]["name"], "submitted": sub["submitted_at"],
        "score": now, "band": band,
        "finding": R.finding(form, base, area_list, issue_list, len(A["route"]) if A["route_ok"] else None, qs),
        "coverage": R.coverage_text(form, R.coverage(form, qs, base)),
        "critical": "Critical check: " + R.critical_text(R.critical_check(gap_list, qs), now),
        "backed": f"Backed by details: {backed['backed']} of {backed['claimed']} ({R.pct(backed['percent'])})" if backed else "",
        "areas": sorted(area_list, key=lambda a: -1 if a["raw"] is None else a["raw"]),
        "issues": [{"label": i["id"], "text": i["text"], "priority": i["priority"],
                    "action": R.ACTIONS[i["action"]][0] if i["action"] else "", "holds_back": i["holds_back"],
                    "fix": R.fix_text(gap_by_id[i["id"]]["fix"])}
                   for i in issue_list[:10]],
        "plan": plan_rows, "invite": INVITE if first and "quick" not in submitted else "",
    }
    return R.report_html(ctx).encode("utf-8")


st.space("small")
with st.container(border=True, key="card_next"):
    if first and "quick" not in submitted:
        st.html('<div class="nx"><i>bolt</i><div><b>Go deeper with the Quick diagnostic</b><p>First look covers only '
                'your website and social media. The Quick diagnostic checks 40 key parameters across all 8 areas, '
                'from compliance to fundraising.</p></div></div>')
    else:
        st.html('<div class="nx"><i>edit_note</i><div><b>Next step</b><p>Fix the issues in your plan, update those '
                'answers, and submit again to see your new result here.</p></div></div>')
    with st.container(horizontal=True, gap="small"):
        if first and "quick" not in submitted:
            if st.button("Start the Quick diagnostic", type="primary", icon=":material/arrow_forward:",
                         icon_position="right", key="next_form"):
                start_form("quick")
        if st.button("Update answers", type="secondary" if first and "quick" not in submitted else "primary",
                     icon=":material/edit_note:", key="update_answers"):
            start_form(form)
        if gap_list:
            st.download_button("Download gaps (CSV)", csv_bytes, file_name=f"{form}_gaps.csv", mime="text/csv",
                               icon=":material/download:", on_click="ignore", key="dl_csv")
        st.download_button("Download report (HTML)", report_bytes, file_name=f"credibility_assessment_{form}_"
                           f"{sub['submitted_at']:%Y%m%d}.html", mime="text/html", icon=":material/description:",
                           on_click="ignore", key="dl_report", help="One file, laid out for A4 printing")

with st.expander("All answers", icon=":material/list_alt:"):
    rows = []
    for q in qs:
        a = snap["answers"].get(q["id"]) or {}
        r = base["results"][q["id"]]
        given = {"A": "Yes", "N": "No"}.get(a.get("status"), "Not answered") if first else STATUS_TEXT.get(a.get("status"), "Not answered")
        counted = {"A": "Yes", "N": "No"}.get(r["status"], "Not answered") if first else STATUS_TEXT.get(r["status"], "Not answered")
        rows.append({"ID": q["id"], "Parameter": q["text"], "Area": area_names[R.area_of(form, q)],
                     "Your answer": given, "Counted as": counted, "Note": r.get("reason", "")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, height=360,
                 column_config={"Parameter": st.column_config.TextColumn(width="large")})

st.caption("This result is based only on what you entered. No document has been checked.")
