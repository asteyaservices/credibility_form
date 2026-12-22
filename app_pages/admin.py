import altair as alt
import pandas as pd
import streamlit as st

import db
import ui

if ui.user()["role"] != "admin":  # re-check on the server; the menu alone is not a security boundary
    st.error("This page is for admins only.")
    st.stop()

users = pd.DataFrame(db.admin_users())
latest = pd.DataFrame(db.admin_latest_submissions())
ngos = users[users["role"] == "ngo"] if not users.empty else users


def csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")  # BOM so Excel opens Indian-language text correctly


# ---------- Title band with the KPIs ----------
detailed = latest[latest["form"] == "detailed"] if not latest.empty else latest
kpis = [
    (len(ngos), "NGOs registered"),
    (latest["user_id"].nunique() if not latest.empty else 0, "NGOs that submitted"),
    (f"{detailed['overall'].astype(float).mean():.1f}%" if not detailed.empty else "–", "average detailed score"),
    (int((detailed["band"] == "high").sum()) if not detailed.empty else 0, "detailed at 90% or above"),
]
ui.page_header("Admin", "All NGOs at a glance", "Latest submission of each NGO, common gaps, and exports.",
               "".join(f'<div class="pg-stat"><b>{v}</b><span>{label}</span></div>' for v, label in kpis))
st.space("small")

overview, common, one = st.tabs(["All NGOs", "Common gaps", "One NGO"])

# ---------- All NGOs ----------
with overview:
    if ngos.empty:
        st.info("No NGO has registered yet.")
    else:
        table = ngos[["id", "org_name", "name", "email", "phone", "legal_form", "employees",
                      "foreign_contribution", "created_at"]].copy()
        for form in ui.FORMS:
            part = latest[latest["form"] == form][["user_id", "overall", "submitted_at"]] if not latest.empty else None
            if part is not None and not part.empty:
                part = part.rename(columns={"overall": f"{form}_score", "submitted_at": f"{form}_date"})
                table = table.merge(part, left_on="id", right_on="user_id", how="left").drop(columns="user_id")
            else:
                table[f"{form}_score"], table[f"{form}_date"] = None, None
        for form in ui.FORMS:
            table[f"{form}_score"] = pd.to_numeric(table[f"{form}_score"])

        search = st.text_input("Search organisation", placeholder="Type part of a name", icon=":material/search:")
        if search:
            table = table[table["org_name"].str.contains(search, case=False, regex=False)]

        st.dataframe(
            table.drop(columns="id"), hide_index=True, alt="All registered NGOs with their latest score on each form",
            column_config={
                "org_name": "Organisation", "name": "Contact", "email": "Email ID", "phone": "Phone",
                "legal_form": "Registered as", "employees": "Employees", "foreign_contribution": "Foreign funds",
                "created_at": st.column_config.DatetimeColumn("Registered", format="DD MMM YYYY"),
                **{f"{k}_score": st.column_config.ProgressColumn(f"{v['name']} %", min_value=0, max_value=100,
                                                                 format="%.1f%%")
                   for k, v in ui.FORMS.items()},
                **{f"{k}_date": st.column_config.DatetimeColumn(f"{v['name']} date", format="DD MMM YYYY")
                   for k, v in ui.FORMS.items()},
            })

        with st.container(horizontal=True):
            st.download_button("NGO summary (CSV)", csv(table), "ngo_summary.csv", "text/csv",
                               icon=":material/download:")
            st.download_button("All submissions (CSV)", csv(pd.DataFrame(db.admin_all_submissions())),
                               "all_submissions.csv", "text/csv", icon=":material/download:")
            st.download_button("All answers with key details (CSV)", csv(pd.DataFrame(db.admin_answers())),
                               "all_answers.csv", "text/csv", icon=":material/download:")

# ---------- Common gaps ----------
with common:
    gform = st.segmented_control("Form", ["detailed", "quick", "first"], format_func=lambda k: ui.FORMS[k]["name"],
                                 default="detailed", required=True, key="admin_gap_form")
    gaps = pd.DataFrame(db.admin_latest_gaps(gform))
    if gaps.empty:
        st.info("No gaps recorded for this form yet.")
    else:
        top = (gaps.groupby("question_id")["user_id"].nunique().rename("NGOs").reset_index()
               .sort_values("NGOs", ascending=False).head(15))
        top["Parameter"] = top["question_id"]
        top["Text"] = top["question_id"].map(ui.QUESTION_TEXT)
        with st.container(border=True, key="card_admin_gaps"):
            st.subheader("Most common gaps")
            st.caption("Number of NGOs whose latest submission has this gap.")
            chart = alt.Chart(top).mark_bar(cornerRadiusEnd=3).encode(
                x=alt.X("NGOs:Q", title="NGOs", axis=alt.Axis(tickMinStep=1)),
                y=alt.Y("Parameter:N", sort="-x", title=None),
                tooltip=["Parameter", "Text", "NGOs"])
            st.altair_chart(chart, alt="Parameters most often not met, by number of NGOs")
            st.dataframe(top[["Parameter", "Text", "NGOs"]], hide_index=True, alt="Most common gaps")

    if gform != "first":
        mods = pd.DataFrame(db.admin_latest_module_scores())
        mods = mods[(mods["form"] == gform) & mods["percent"].notna()] if not mods.empty else mods
        if not mods.empty:
            avg = mods.assign(percent=mods["percent"].astype(float)).groupby("module_name")["percent"].mean().reset_index()
            with st.container(border=True, key="card_admin_modules"):
                st.subheader("Average score by module")
                st.altair_chart(
                    alt.Chart(avg).mark_bar(cornerRadiusEnd=3).encode(
                        x=alt.X("percent:Q", scale=alt.Scale(domain=[0, 100]), title="Average score (%)"),
                        y=alt.Y("module_name:N", sort="-x", title=None),
                        tooltip=[alt.Tooltip("module_name:N", title="Module"),
                                 alt.Tooltip("percent:Q", title="Average %", format=".1f")]),
                    alt="Average module score across NGOs' latest submissions")

# ---------- One NGO ----------
with one:
    if ngos.empty:
        st.info("No NGO has registered yet.")
    else:
        options = dict(zip(ngos["id"], ngos["org_name"] + " · " + ngos["email"]))
        uid = st.selectbox("NGO", list(options), format_func=options.get, index=None, placeholder="Choose an NGO",
                           key="admin_ngo")
        if uid is not None:
            subs = db.user_submissions(int(uid))
            if subs:
                seen = {}
                for s in subs:
                    seen.setdefault(s["form"], s)
                with st.container(horizontal=True):
                    for k, s in seen.items():
                        st.metric(ui.FORMS[k]["name"], f"{float(s['overall']):g}%", border=True,
                                  help=f"Submitted {s['submitted_at']:%d %b %Y}")
                latest_detail = seen.get("detailed") or seen.get("quick") or seen.get("first")
                g = pd.DataFrame(db.submission_gaps(latest_detail["id"]))
                if not g.empty:
                    st.markdown(f"**Gaps in latest {ui.FORMS[latest_detail['form']]['name']}**")
                    g["Text"] = g["question_id"].map(ui.QUESTION_TEXT)
                    st.dataframe(g[["question_id", "Text", "reason", "proof_failed"]], hide_index=True,
                                 alt="Gaps of the selected NGO",
                                 column_config={"question_id": "Parameter", "reason": "Reason",
                                                "proof_failed": st.column_config.CheckboxColumn("Details failed")})
            else:
                st.caption("No submissions yet.")
            answers = pd.DataFrame(db.admin_answers(int(uid)))
            st.markdown("**All answers**")
            if answers.empty:
                st.caption("No answers yet.")
            else:
                answers["status"] = answers["status"].map(ui.STATUS).fillna("")
                st.dataframe(answers, hide_index=True, alt="All answers and key details of the selected NGO")
                st.download_button("Download this NGO's answers (CSV)", csv(answers), f"answers_{uid}.csv",
                                   "text/csv", icon=":material/download:")
