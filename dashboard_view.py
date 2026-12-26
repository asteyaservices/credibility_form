"""Score dashboard: drawing only. Every number and sentence comes from dashboard_logic.

Native Streamlit parts first (containers, columns, selectboxes, expanders, buttons); Plotly for the growth
chart; small HTML only for the score scale, tiles and bars. Every stored or entered text is escaped.
Containers carry keys starting with "dash_" so the CSS below can reach them.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape

import plotly.graph_objects as go
import streamlit as st

import dashboard_logic as D

INK, SOFT, LINE, MAIN, ACCENT = "#1d1836", "#5b5775", "#dedbea", "#3b2a9b", "#a3096f"
BAND_FILL = {"high": "#C6EFCE", "mid": "#FFEB9C", "low": "#FFC7CE"}
BAR = {"high": "#0AAC23", "mid": "#FBB315", "low": "#DC3C3D"}
ICON = {"A": "✓", "N": "✕", "D": "…", "P": "!", "X": "–"}
SPLIT = {"A": "#0a7d1c", "N": "#c22a2c", "D": "#fbb315", "P": "#a3096f", "X": "#c3c1cf"}
FIRST_ROWS = 10


def band_of(p: float) -> str:
    return "high" if p >= 90 else "mid" if p >= 75 else "low"


def icon(status: str) -> str:
    return f'<span class="ic i{status}" aria-hidden="true">{ICON[status]}</span>'


def style() -> None:
    st.html(f"""<style>
  [class*="st-key-dash_card_"] {{ background: #fff; border: 1px solid {LINE} !important; border-radius: 14px !important;
    padding: 24px !important; }}
  .dz h1, .dz h2, .dz-big {{ font-family: 'Plus Jakarta Sans', 'Segoe UI', system-ui, sans-serif; color: {INK};
    letter-spacing: -.01em; margin: 0; padding: 0; line-height: 1.2; }}
  .dz h1 {{ font-size: clamp(1.7rem, 4vw, 2.3rem); font-weight: 700; }}
  .dz h2 {{ font-size: 1.3rem; font-weight: 700; }}
  .dz p {{ margin: 0; }}
  .dz .mu {{ color: {SOFT}; font-size: .95rem; margin-top: 4px; }}
  .dz-big {{ font-size: 4.2rem !important; line-height: 1 !important; font-weight: 700; letter-spacing: -.04em !important;
    font-variant-numeric: tabular-nums; }}
  .dz .pill {{ display: inline-block; margin-top: 8px; padding: 5px 12px; border-radius: 6px; font-weight: 650;
    color: {INK}; }}
  .dz .meter {{ position: relative; height: 14px; margin: 30px 0 26px; display: flex; gap: 2px; }}
  .dz .meter i {{ height: 100%; }}
  .dz .meter i:nth-child(1) {{ width: 75%; background: #FFC7CE; border-radius: 7px 0 0 7px; }}
  .dz .meter i:nth-child(2) {{ width: 15%; background: #FFEB9C; }}
  .dz .meter i:nth-child(3) {{ width: 10%; background: #C6EFCE; border-radius: 0 7px 7px 0; }}
  .dz .meter u {{ position: absolute; top: -6px; width: 4px; height: 26px; margin-left: -2px; border-radius: 2px;
    background: {INK}; box-shadow: 0 0 0 2px #fff; }}
  .dz .meter span {{ position: absolute; top: 22px; font-size: .8rem; color: {SOFT}; transform: translateX(-50%); }}
  .dz .say h2 {{ font-size: 1.65rem; }}
  .dz .say ul {{ list-style: none; margin: 14px 0 0; padding: 0; display: grid; gap: 9px; }}
  .dz .say li {{ display: grid; grid-template-columns: 128px minmax(0, 1fr); gap: 14px; margin: 0; color: {INK}; }}
  .dz .say li b {{ color: {MAIN}; }}
  .dz .split {{ display: flex; gap: 2px; height: 16px; }}
  .dz .split i {{ min-width: 4px; border-radius: 3px; }}
  .dz .legend {{ display: flex; flex-wrap: wrap; gap: 6px 24px; margin-top: 12px; font-size: .92rem; color: {INK}; }}
  .dz .legend > span {{ display: flex; align-items: center; gap: 5px; }}
  .dz .ic {{ display: inline-grid; place-items: center; width: 20px; height: 20px; border-radius: 50%; font-size: .75rem;
    font-weight: 700; color: #fff; flex: none; margin-right: 7px; line-height: 1; }}
  .dz .iA {{ background: #0a7d1c; }} .dz .iN {{ background: #c22a2c; }} .dz .iD {{ background: #fbb315; color: {INK}; }}
  .dz .iP {{ background: {ACCENT}; }} .dz .iX {{ background: #c3c1cf; color: {INK}; }}
  .dz .must {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-top: 4px; }}
  .dz .must.two {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .dz .must > div {{ border: 1px solid {LINE}; border-radius: 10px; padding: 12px 14px; display: flex; color: {INK}; }}
  .dz .must p:first-child {{ font-weight: 600; }}
  .dz .must p + p {{ font-size: .88rem; color: {SOFT}; margin-top: 2px; }}
  .dz .must .mN {{ background: #fff1f1; border-color: #f0b9ba; }}
  .dz .must .mP {{ background: #fdf0f8; border-color: #e5b3d3; }}
  .dz .must .mD, .dz .must .due {{ background: #fff8e6; border-color: #eccf86; }}
  .dz .th {{ font-size: .92rem; font-weight: 600; color: {SOFT}; }}
  .dz .sb {{ display: flex; align-items: center; gap: 10px; }}
  .dz .sb b {{ width: 54px; font-variant-numeric: tabular-nums; color: {INK}; }}
  .dz .sb div {{ position: relative; flex: 1; height: 12px; background: #eceaf4; border-radius: 4px; }}
  .dz .sb i {{ display: block; height: 100%; border-radius: 4px; }}
  .dz .sb div::before, .dz .sb div::after {{ content: ""; position: absolute; top: -3px; bottom: -3px; width: 1px;
    background: #6b6785; left: 75%; }}
  .dz .sb div::after {{ left: 90%; }}
  .dz .cell {{ font-size: .92rem; color: {INK}; line-height: 1.5; }}
  .dz .f {{ font-weight: 600; }}
  .dz .ar {{ font-size: .86rem; color: {SOFT}; margin-top: 2px; }}
  .dz .then {{ font-size: .86rem; color: {SOFT}; margin-top: 4px; }}
  .dz .tag {{ display: inline-block; font-size: .82rem; font-weight: 600; padding: 3px 9px; border-radius: 6px;
    background: #eceaf4; color: {INK}; }}
  .dz .g-law {{ background: #ffdfe0; }} .dz .g-details {{ background: #f9dcee; }} .dz .g-draft {{ background: #ffedbf; }}
  .dz .gain {{ font-weight: 700; font-size: 1.05rem; font-variant-numeric: tabular-nums; color: {INK}; }}
  .dz .ml {{ display: none; }}
  .dz .det p {{ color: {SOFT}; font-size: .9rem; margin-top: 6px; white-space: pre-line; }}
  .dz .det p:first-child {{ margin-top: 0; }}
  .dz .all {{ list-style: none; padding: 0; margin: 0; columns: 3; column-gap: 28px; }}
  .dz .all li {{ break-inside: avoid; padding: 5px 0; font-size: .92rem; display: flex; color: {INK}; margin: 0; }}
  .dz .all li span span {{ color: {SOFT}; }}
  [class*="st-key-dash_row_"] {{ border-top: 1px solid {LINE}; padding-top: 12px; }}
  [class*="st-key-dash_row_"] [data-testid="stExpander"] details {{ border: 0; }}
  [class*="st-key-dash_row_"] [data-testid="stExpander"] summary {{ padding: 2px 0; font-size: .88rem; color: {MAIN}; }}
  [class*="st-key-dash_row_"] [data-testid="stExpanderDetails"] {{ padding: 4px 0 6px; }}
  [class*="st-key-dash_row_"] button[kind="tertiary"] {{ min-height: 0; padding: 0; }}
  [class*="st-key-dash_row_"] button[kind="tertiary"] p {{ font-size: .88rem; text-decoration: underline;
    text-underline-offset: 3px; color: {MAIN}; }}
  @media (max-width: 640px) {{
    [class*="st-key-dash_card_"] {{ padding: 18px 16px !important; }}
    .dz .say li {{ grid-template-columns: minmax(0, 1fr); gap: 0; }}
    .dz .must, .dz .must.two {{ grid-template-columns: minmax(0, 1fr); }}
    .dz .all {{ columns: 1; }}
    .dz .ml {{ display: inline; color: {SOFT}; font-size: .85rem; font-weight: 400; }}
    [class*="st-key-dash_head_"] {{ display: none; }}
    [class*="st-key-dash_row_"] [data-testid="stHorizontalBlock"] {{ gap: 4px; }}
  }}
  @media (min-width: 641px) and (max-width: 1000px) {{ .dz .must {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
</style>""")


def html(body: str) -> None:
    st.html(f'<div class="dz">{body}</div>')


# ---------- 1. Header ----------

def header(org: str, submitted: str | None = None) -> None:
    html(f'<h1>Score dashboard</h1><p class="mu">{escape(org)}'
         f'{f", submitted {escape(submitted)}" if submitted else ""}</p>')


# ---------- 2. Summary card ----------

def summary(d: dict) -> None:
    n, band = d["score_shown"], d["band"] or band_of(d["score_shown"])
    lines = "".join(f"<li><b>{escape(k)}</b><span>{escape(v)}.</span></li>" for k, v in D.summary_lines(d))
    with st.container(border=True, key=f"dash_card_summary_{d['form']}"):
        left, right = st.columns([1, 2.4], gap="large")
        with left:
            html(f"""<p class="dz-big">{D.num(n)}%</p><span class="pill" style="background:{BAND_FILL[band]}">
              {escape(D.BAND_LABEL[band])}</span>
              <div class="meter" role="img" aria-label="Score {D.num(n)} on a scale with marks at 75 and 90">
                <i></i><i></i><i></i><u style="left:{min(max(n, 0), 100)}%"></u>
                <span style="left:75%">75</span><span style="left:90%">90</span></div>""")
        with right:
            html(f'<div class="say"><h2>{escape(D.headline(d))}</h2><ul>{lines}</ul></div>')
        counts = d["status_counts"]
        say = D.FIRST_LABEL if d["first"] else D.STATUS_LABEL
        split = "".join(f'<i style="flex:{c};background:{SPLIT[k]}" title="{say.get(k, k)}: {c}"></i>' for k, c in counts.items())
        legend = "".join(f"<span>{icon(k)}<b>{c}</b>&nbsp;{escape(say.get(k, k))}</span>" for k, c in counts.items())
        html(f'<div class="split" aria-hidden="true">{split}</div><div class="legend">{legend}</div>')


# ---------- 3. Must-have documents, or what a donor finds online ----------

def tiles(d: dict, tile_list: list[dict]) -> None:
    with st.container(border=True, key=f"dash_card_tiles_{d['form']}"):
        if d["first"]:
            title, sub, cls = "What a donor finds online", "", "must two"
        else:
            title, sub, cls = ("Must-have documents", "Donors usually ask for these first. Check them even when the "
                               "score is high.", "must")
        cells = "".join(
            f'<div class="m{t["status"]}{" due" if t["due"] else ""}">'
            f'{icon("D").replace(ICON["D"], "!") if t["due"] else icon(t["status"])}'
            f'<span><p>{escape(t["name"])}</p><p>{escape(t["note"])}</p></span></div>' for t in tile_list)
        html(f'<h2>{title}</h2>{f"<p class=mu>{escape(sub)}</p>" if sub else ""}')
        html(f'<div class="{cls}">{cells}</div>')


# ---------- 4. Score by dimension (First look: by area) ----------

def areas(d: dict, on_see: Callable[[str], None]) -> None:
    form = d["form"]
    with st.container(border=True, key=f"dash_card_areas_{form}"):
        html(f'<h2>Score by {D.area_word(d)}</h2><p class="mu">The thin lines mark 75% and 90%.</p>')
        widths = [21, 27, 12, 40]
        with st.container(key=f"dash_head_areas_{form}"):
            for col, name in zip(st.columns(widths, gap="small"), [D.area_word(d).capitalize(), "Score", "Available", "What is missing"]):
                with col:
                    html(f'<p class="th">{name}</p>')
        for c in d["areas"]:
            with st.container(key=f"dash_row_area_{form}_{c['id']}"):
                c1, c2, c3, c4 = st.columns(widths, gap="small")
                with c1:
                    html(f'<p class="cell f">{escape(c["name"])}</p>')
                with c2:
                    if c["percent"] is None:
                        html('<p class="cell">Not applicable</p>')
                    else:
                        html(f'<div class="sb"><b>{D.num(c["percent"])}%</b><div><i style="width:{c["percent"]}%;'
                             f'background:{BAR[band_of(c["percent"])]}"></i></div></div>')
                with c3:
                    html(f'<p class="cell"><span class="ml">Available: </span>{c["in_place"]} of {c["applicable"]}</p>')
                with c4:
                    if c["actions"]:
                        html(f'<p class="cell">{escape(D.some(c["missing"], 3))}.</p>')
                        st.button(f"See {D.plural(len(c['actions']), 'action')}", key=f"see_{form}_{c['id']}",
                                  type="tertiary", on_click=on_see, args=(c["id"],))
                    elif c["percent"] is not None:
                        html('<p class="cell">Nothing. Everything here is Available.</p>')


# ---------- 5. How the score can grow ----------

def growth_chart(d: dict) -> None:
    g = d["growth"]
    if d["first"] or not g:
        return
    with st.container(border=True, key=f"dash_card_growth_{d['form']}"):
        html('<h2>How the score can grow</h2><p class="mu">Each bar shows the points added when that group of '
             'actions is done, in this order.</p>')
        # (label, small line under it, from, width, colour, score text, hover name). Each label sits above its
        # bar, left-aligned, so the bars keep the full width on a phone.
        rows = [("Today", "", 0.0, d["score"], "#8b87a3", f"<b>{D.num(d['score_shown'])}%</b>", "Today")]
        for x in g:
            extra = f", {D.plural(x['follow_ons'], 'follow-on')}" if x["follow_ons"] else ""
            rows.append((x["label"], f"{D.plural(x['actions'], 'action')}{extra}", x["from"], x["to"] - x["from"], MAIN,
                         f"<b>{D.num(x['to'])}%</b><br><span style='color:{SOFT}'>+{D.num(x['added'])}</span>",
                         x["label"]))
        ys = list(range(len(rows)))
        fig = go.Figure(go.Bar(
            y=ys, x=[max(r[3], 0.4) for r in rows], base=[r[2] for r in rows], orientation="h",
            marker={"color": [r[4] for r in rows], "cornerradius": 4}, width=0.3,
            customdata=[[r[6], D.num(r[2] + r[3])] for r in rows],
            hovertemplate="%{customdata[0]}: %{customdata[1]}%<extra></extra>"))
        for mark in (75, 90):
            fig.add_vline(x=mark, line={"color": "#8b87a3", "width": 1, "dash": "dash"})
            fig.add_annotation(x=mark, y=1.0, yref="paper", yanchor="bottom", text=f"{mark}%", showarrow=False,
                               font={"size": 12, "color": SOFT})
        for y, (label, sub, _, _, _, end, _) in zip(ys, rows):
            small = f"<br><span style='color:{SOFT};font-size:12px'>{sub}</span>" if sub else ""
            fig.add_annotation(x=0, y=y - 0.17, xanchor="left", yanchor="bottom", text=f"<b>{label}</b>{small}",
                               showarrow=False, align="left", font={"size": 13, "color": INK},
                               bgcolor="#fff", borderpad=1)  # white behind the text: the 75/90 lines pass under it
            fig.add_annotation(x=1.0, xref="paper", xanchor="left", xshift=10, y=y, text=end, showarrow=False,
                               align="left", font={"size": 13, "color": INK})
        fig.update_layout(
            height=50 + 78 * len(rows), margin={"l": 4, "r": 72, "t": 26, "b": 4}, showlegend=False,
            plot_bgcolor="#fff", paper_bgcolor="#fff", dragmode=False,
            font={"family": "Inter, sans-serif", "color": INK, "size": 13},
            xaxis={"range": [0, 100], "visible": False, "fixedrange": True},
            yaxis={"range": [len(rows) - 0.6, -0.9], "visible": False, "fixedrange": True},
        )
        steps = ", ".join(f"{x['label']} {D.num(x['to'])}%" for x in g)
        st.plotly_chart(fig, theme=None, key=f"growth_{d['form']}", config={"displayModeBar": False, "responsive": True},
                        alt=f"Score today {D.num(d['score_shown'])}%, then after each group of actions: {steps}")


# ---------- Score trend: every submission of this form ----------

def trend(d: dict, points: list[dict]) -> None:
    """points: oldest first, as dashboard_logic.trend() takes them. A line of overall scores (dates spaced
    by real time) with the 75% and 90% lines, then a table of every submission, newest first."""
    t = D.trend(points, [] if d["first"] else [{"id": c["id"], "name": c["name"]} for c in d["areas"]])
    with st.container(border=True, key=f"dash_card_trend_{d['form']}"):
        html(f'<h2>Your score trend</h2><p class="mu">{escape(t["say"])}</p>')
        xs = [p["day"] for p in points]
        ys = [D.r1(p["score"]) for p in points]
        fig = go.Figure(go.Scatter(
            x=xs, y=ys, mode="lines+markers+text", line={"color": MAIN, "width": 2},
            marker={"size": 10, "color": MAIN, "line": {"color": "#fff", "width": 2}},
            text=[f"{D.num(y)}%" if i in (0, len(ys) - 1) else "" for i, y in enumerate(ys)],
            textposition="top center", textfont={"size": 13, "color": INK},
            customdata=[D.show_date(x) for x in xs], hovertemplate="%{customdata}: %{y}%<extra></extra>"))
        for mark in (75, 90):
            fig.add_hline(y=mark, line={"color": "#8b87a3", "width": 1, "dash": "dash"},
                          annotation_text=f"{mark}%", annotation_position="right",
                          annotation_font={"size": 12, "color": SOFT})
        fig.update_layout(
            height=260, margin={"l": 4, "r": 44, "t": 24, "b": 4}, showlegend=False, dragmode=False,
            plot_bgcolor="#fff", paper_bgcolor="#fff", font={"family": "Inter, sans-serif", "color": INK, "size": 13},
            xaxis={"fixedrange": True, "showgrid": False, "tickformat": "%d %b %Y",
                   "tickvals": xs if len(xs) <= 6 else None},
            yaxis={"range": [0, 108], "fixedrange": True, "tickvals": [0, 50, 100], "gridcolor": "#efedf5"})
        st.plotly_chart(fig, theme=None, key=f"trend_{d['form']}", config={"displayModeBar": False, "responsive": True},
                        alt="Overall score at each submission. The figures are in the table below.")
        st.dataframe(t["rows"], hide_index=True)


# ---------- 6. Action plan ----------

def action_plan(d: dict, area_key: str, type_key: str, all_key: str, on_update: Callable[[str], None] | None,
                open_form: Callable[[], None]) -> None:
    """on_update None: read-only (an admin viewing an NGO), so no "Update this answer" buttons."""
    form, first = d["form"], d["first"]
    if not d["actions"]:
        return
    names = {c["id"]: c["name"] for c in d["areas"]}
    with st.container(border=True, key=f"dash_card_plan_{form}"):
        head, filters = st.columns([1, 1.2], vertical_alignment="bottom")
        area_ids = [""] + [c["id"] for c in d["areas"] if c["actions"]]
        type_ids = [""] + [g["group"] for g in d["growth"]]
        if st.session_state.get(area_key) not in area_ids:
            st.session_state[area_key] = ""
        if st.session_state.get(type_key) not in type_ids:
            st.session_state[type_key] = ""
        with filters:
            with st.container(horizontal=True, gap="small"):
                st.selectbox(D.area_word(d).capitalize(), area_ids, key=area_key,
                             format_func=lambda k: names.get(k, f"All {D.area_word(d)}s"),
                             width=230)
                if not first:
                    st.selectbox("Type", type_ids, key=type_key, format_func=lambda k: D.GROUPS.get(k, "All types"),
                                 width=230)
        shown = D.filter_actions(d, st.session_state[area_key] or None,
                                 None if first else st.session_state[type_key] or None)
        with head:
            html(f'<h2>Action plan</h2><p class="mu" role="status">{D.plural(len(shown), "action")}, '
                 'most important first.</p>')

        widths = [37, 50, 13] if first else [37, 33, 17, 13]
        with st.container(key=f"dash_head_plan_{form}"):
            heads = ["What we found", "What to do"] + ([] if first else ["Type"]) + ["Score gain"]
            for col, name in zip(st.columns(widths, gap="medium"), heads):
                with col:
                    html(f'<p class="th">{name}</p>')
        show_all = st.session_state.get(all_key, False)
        for a in shown if show_all else shown[:FIRST_ROWS]:
            q, qid = a["question"], a["id"]
            with st.container(key=f"dash_row_act_{form}_{qid}"):
                cols = st.columns(widths, gap="medium")
                with cols[0]:
                    html(f'<p class="cell f">{escape(a["finding"])}</p><p class="ar">{escape(names[a["area"]])}</p>')
                    with st.expander("Details", key=f"det_{form}_{qid}"):
                        parts = [f"{'' if first else qid + '. '}{q['text']}"]
                        body = f"<p>{escape(parts[0])}</p>"
                        if q.get("meaning"):
                            body += f"<p>{escape(q['meaning'])}</p>"
                        if q.get("note"):
                            body += f"<p><b>Rule or standard:</b> {escape(q['note'])}</p>"
                        html(f'<div class="det">{body}</div>')
                with cols[1]:
                    then = (f'<p class="then">Then: {escape(D.join_names(a["follow_on_names"]))}.</p>'
                            if a["follow_ons"] else "")
                    html(f'<p class="cell">{escape(a["todo"])}</p>{then}')
                    if on_update and st.button("Update this answer", key=f"upd_{form}_{qid}", type="tertiary",
                                               on_click=on_update, args=(qid,)):
                        open_form()
                if not first:
                    with cols[2]:
                        html(f'<span class="tag g-{a["group"]}">{escape(a["type"])}</span>')
                with cols[-1]:
                    more = (f'<p class="then">+{D.num(a["extra"])} more from follow-ons</p>' if a["extra"] > .05 else "")
                    html(f'<p><span class="ml">Score gain: </span><span class="gain">+{D.num(a["own"])}</span></p>{more}')
        if not shown:
            html('<p class="cell">No actions match this choice.</p>')
        if len(shown) > FIRST_ROWS:
            label = "Show the first 10" if show_all else f"Show all {len(shown)} actions"
            st.button(label, key=f"dash_more_{form}",
                      on_click=lambda: st.session_state.__setitem__(all_key, not show_all))


# ---------- 7. All answers ----------

def all_answers(d: dict) -> None:
    say = D.STATUS_LABEL
    with st.container(border=True, key=f"dash_card_all_{d['form']}"):
        html("<h2>All answers</h2>")
        for c in d["areas"]:
            with st.expander(f"{c['name']}: {c['in_place']} of {c['applicable']} Available", key=f"all_{d['form']}_{c['id']}"):
                items = "".join(
                    f'<li>{icon(d["status"][qid])}<span>{escape(d["items"][qid]["short_name"])}'
                    f'<span>, {escape(say[d["status"][qid]].lower())}</span></span></li>' for qid in c["questions"])
                html(f'<ul class="all">{items}</ul>')
