"""Admin: all NGOs and their scores, users (reset password, turn off/on, admin role, sign out),
common gaps, one NGO in detail (with its Score dashboard), Expert-Guided requests (accept or close, add
reports, see the NGO's documents), and a log of every admin change."""

import altair as alt
import pandas as pd
import streamlit as st

import auth
import db
import guided
import privacy
import ui

me = ui.user()
if me["role"] != "admin":  # re-check on the server; the menu alone is not a security boundary
    st.error("This page is for admins only.")
    st.stop()
st.session_state.pop("admin_view", None)  # back from viewing an NGO's dashboard
if st.session_state.pop("adm_denied", False):
    st.error("You are no longer an admin, so that change was not made.", icon=":material/block:")
    st.stop()

users = pd.DataFrame(db.admin_users())
latest = pd.DataFrame(db.admin_latest_submissions())
ngos = users[users["role"] == "ngo"] if not users.empty else users
# Figures about NGOs leave out staff (admin) accounts' own test submissions
ngo_ids = set(ngos["id"]) if not ngos.empty else set()
ngo_latest = latest[latest["user_id"].isin(ngo_ids)] if not latest.empty else latest
ACTIONS = {"reset_password": "Password reset", "turn_off": "Account turned off", "turn_on": "Account turned on",
           "make_admin": "Made admin", "remove_admin": "Admin role removed", "sign_out": "Signed out everywhere",
           "guided_accepted": "Expert-Guided request accepted", "guided_closed": "Expert-Guided request closed",
           "add_report": "Report added", "erase_account": "Account erased on request", "remove_report": "Report removed", "remove_upload": "Document removed"}
REQUEST_STATUS = {"interested": "Interest sent", "accepted": "Accepted", "closed": "Closed"}


def keep_selection(table_key: str, ids) -> None:
    """Streamlit keeps a table's selected row by position. When the rows change (an action, a search, a
    filter, another admin), that position points at a different account or past the end, so forget it."""
    ids = tuple(int(i) for i in ids)
    if st.session_state.get(f"_{table_key}_ids") != ids:
        st.session_state.pop(table_key, None)
    st.session_state[f"_{table_key}_ids"] = ids


def picked_row(event, frame: pd.DataFrame):
    rows = event.selection.rows
    return frame.iloc[rows[0]] if rows and rows[0] < len(frame) else None


def csv(df: pd.DataFrame) -> bytes:
    return ui.csv_bytes(df)


def open_dashboard(uid: int) -> None:
    """Show this NGO's Score dashboard, read-only (the page checks the admin role again)."""
    st.session_state.admin_view = int(uid)
    st.switch_page("app_pages/result.py")


# ---------- Account actions (callbacks: they run before the page is drawn, so tables show the change) ----------

def admin_action(fn):
    """Run fn only if this person is still an active admin, read afresh from MySQL. Callbacks run before the
    page's own role check, with `me` from the previous page load, so a removed or turned-off admin could
    otherwise keep acting from a page that was already open."""
    def run(*args):
        s = db.user_status(me["id"])
        if not (s and s["active"] and s["role"] == "admin"):
            ui.forget_account_status()  # the next page load signs them out or drops the Admin page
            st.session_state.adm_denied = True
            return
        fn(*args)
    return run


def _done(uid: int, message: str) -> None:
    ui.forget_account_status()  # the user's open sessions see the change on their next page load
    st.session_state.adm_msg = (uid, message)


@admin_action
def reset_password(uid: int) -> None:
    temp = auth.temp_password()
    db.admin_reset_password(me["id"], uid, auth.hash_password(temp))
    st.session_state.adm_temp = (uid, temp)  # shown once, then forgotten
    _done(uid, "Password reset. The account was signed out everywhere.")


@admin_action
def set_active(uid: int, active: bool) -> None:
    try:
        db.admin_set_active(me["id"], uid, active)
        _done(uid, "Account turned on." if active else "Account turned off and signed out everywhere.")
    except db.LastAdmin:
        st.session_state.adm_msg = (uid, "error:This is the only active admin. Make someone else an admin first.")


@admin_action
def set_role(uid: int, role: str) -> None:
    try:
        db.admin_set_role(me["id"], uid, role)
        _done(uid, "Now an admin." if role == "admin" else "Admin role removed.")
    except db.LastAdmin:
        st.session_state.adm_msg = (uid, "error:This is the only active admin. Make someone else an admin first.")


@admin_action
def erase_account(uid: int, email: str) -> None:
    """Erase on the person's request (consent withdrawn), after the admin typed the account's email ID."""
    typed = (st.session_state.get(f"adm_erase_confirm_{uid}") or "").strip().lower()
    if typed != email.strip().lower():
        st.session_state.adm_msg = (uid, "error:Type the account's email ID exactly to confirm.")
        return
    try:
        files = db.admin_erase_user(me["id"], uid, privacy.NOTICE_VERSION)
    except db.CannotErase as e:
        st.session_state.adm_msg = (uid, f"error:{e}")
        return
    for f in files:
        guided.delete_file(f)
    ui.forget_account_status()  # their open sessions are signed out on the next page load
    st.session_state.pop("adm_users_table", None)  # the row is gone
    st.session_state.adm_erased = f"Account erased, with {len(files)} uploaded file(s). The consent withdrawal is recorded."


@admin_action
def sign_out_everywhere(uid: int) -> None:
    db.admin_sign_out_everywhere(me["id"], uid)
    _done(uid, "Signed out of every browser.")


# ---------- Expert-Guided actions ----------

@admin_action
def assist_status(rid: int, uid: int, status: str) -> None:
    done = db.admin_assist_set_status(me["id"], rid, status)
    if not done["changed"]:
        msg = "Nothing changed: the request had already been accepted or closed."
    elif status == "closed":
        msg = "Request closed. The NGO keeps its reports and results."
    elif done["copied"]:
        msg = ("Request accepted. The NGO can now open the Expert-Guided Assessment; their Detailed diagnostic "
               "answers were carried over.")
    else:
        msg = ("Request accepted. The NGO can now open the Expert-Guided Assessment; their answers from the "
               "earlier Expert-Guided Assessment are kept.")
    st.session_state.adm_g_msg = (uid, msg)


@admin_action
def add_report(uid: int, key: str) -> None:
    """Save the uploaded report to disk and list it for the NGO."""
    f = st.session_state.get(key)
    title = st.session_state.get(f"adm_rep_title_{uid}")
    if not f or not title:
        st.session_state.adm_g_msg = (uid, "error:Choose a title and a file first.")
        return
    data, name = f.getvalue(), guided.safe_name(f.name)
    problem = guided.check_upload(name, data)
    if problem:
        st.session_state.adm_g_msg = (uid, f"error:{problem}")
        return
    stored = guided.save_file(data)
    try:
        db.document_add(uid, "report", title, name, len(data), stored, me["id"])
    except Exception:  # noqa: BLE001 - never leave a file on disk without its row
        guided.delete_file(stored)
        raise
    st.session_state[f"adm_rep_n_{uid}"] = st.session_state.get(f"adm_rep_n_{uid}", 0) + 1  # empty uploader
    st.session_state.adm_g_msg = (uid, f"{title} added. The NGO sees it on its Expert-Guided page.")


@admin_action
def remove_report(doc_id: int, uid: int) -> None:
    stored = db.document_delete(doc_id, uid, me["id"])
    if stored:
        guided.delete_file(stored)
    st.session_state.adm_g_msg = (uid, "Report removed.")


# ---------- Title band with the KPIs ----------
detailed = ngo_latest[ngo_latest["form"] == "detailed"] if not ngo_latest.empty else ngo_latest
kpis = [
    (len(ngos), "NGOs registered"),
    (ngo_latest["user_id"].nunique() if not ngo_latest.empty else 0, "NGOs that submitted"),
    (f"{detailed['overall'].astype(float).mean():.1f}%" if not detailed.empty else "–", "average detailed score"),
    (int((detailed["band"] == "high").sum()) if not detailed.empty else 0, "detailed at 90% or above"),
]
ui.page_header("Admin", "All NGOs at a glance", "Scores, users and passwords, common gaps, and exports.",
               "".join(f'<div class="pg-stat"><b>{v}</b><span>{label}</span></div>' for v, label in kpis))
st.space("small")

overview, people, common, one, expert, activity = st.tabs(["All NGOs", "Users", "Common gaps", "One NGO",
                                                           "Expert-Guided", "Activity"])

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
            table.drop(columns="id"), hide_index=True, placeholder="", alt="All registered NGOs with their latest score on each form",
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
            # Built only when clicked: every tab's code runs on every rerun of the Admin page
            st.download_button("All submissions (CSV)", lambda: csv(pd.DataFrame(db.admin_all_submissions())),
                               "all_submissions.csv", "text/csv", icon=":material/download:", on_click="ignore")
            st.download_button("All answers with key details (CSV)", lambda: csv(pd.DataFrame(db.admin_answers())),
                               "all_answers.csv", "text/csv", icon=":material/download:", on_click="ignore")

# ---------- Users: reset password, turn off / on, admin role, sign out ----------
with people:
    with st.container(horizontal=True, vertical_alignment="bottom"):
        q = st.text_input("Search users", placeholder="Name, email ID or organisation", icon=":material/search:",
                          key="adm_user_q")
        show = st.segmented_control("Show", ["all", "admin", "off", "temp"], required=True, default="all",
                                    key="adm_user_show", format_func={"all": "Everyone", "admin": "Admins",
                                                                      "off": "Turned off",
                                                                      "temp": "Temporary password"}.get)
    erased = st.session_state.pop("adm_erased", None)
    if erased:
        st.success(erased, icon=":material/check_circle:")
    view = users.copy()
    if q:
        hay = (view["name"] + " " + view["email"] + " " + view["org_name"]).str.lower()
        view = view[hay.str.contains(q.strip().lower(), regex=False)]
    if show == "admin":
        view = view[view["role"] == "admin"]
    elif show == "off":
        view = view[view["active"].astype(int) == 0]
    elif show == "temp":
        view = view[view["must_change_password"].astype(int) == 1]
    view = view.reset_index(drop=True)
    shown = pd.DataFrame({
        "Organisation": view["org_name"], "Name": view["name"], "Email ID": view["email"],
        "Role": view["role"].map({"ngo": "NGO", "admin": "Admin"}),
        "Account": view["active"].astype(int).map({1: "Active", 0: "Turned off"}),
        "Password": view["must_change_password"].astype(int).map({1: "Temporary, not changed yet", 0: ""}),
        "Last sign-in": pd.to_datetime(view["last_login_at"]).dt.strftime("%d %b %Y, %H:%M").fillna("Never"),
        "Registered": pd.to_datetime(view["created_at"]),
    }) if not view.empty else pd.DataFrame()
    keep_selection("adm_users_table", view["id"] if not view.empty else [])
    if shown.empty:
        st.info("No user matches this search.")
    else:
        st.caption("Choose a row to manage that account.")
        event = st.dataframe(
            shown, hide_index=True, placeholder="", on_select="rerun", selection_mode="single-row", key="adm_users_table",
            alt="Registered users with their role, account state and last sign-in",
            column_config={"Registered": st.column_config.DatetimeColumn(format="DD MMM YYYY")})
        row = picked_row(event, view)
        if row is not None:
            uid = int(row["id"])
            u = db.get_user(uid)
            self_ = uid == me["id"]
            active, is_admin = bool(u["active"]), u["role"] == "admin"
            with st.container(border=True, key="card_admin_user"):
                st.subheader(ui.md(u["org_name"]), anchor=False)
                st.caption(f"{ui.md(u['name'])} · {ui.md(u['email'])} · {ui.md(u['phone'])}")
                with st.container(horizontal=True, gap="small"):
                    st.badge("Admin" if is_admin else "NGO", color="violet" if is_admin else "gray")
                    st.badge("Active" if active else "Turned off", color="green" if active else "red",
                             icon=":material/check_circle:" if active else ":material/block:")
                    if u["must_change_password"]:
                        st.badge("Temporary password", color="orange", icon=":material/key:")

                msg = st.session_state.get("adm_msg")
                if msg and msg[0] == uid:
                    if msg[1].startswith("error:"):
                        st.error(msg[1][6:], icon=":material/error:")
                    else:
                        st.success(msg[1], icon=":material/check_circle:")
                temp = st.session_state.get("adm_temp")
                if temp and temp[0] == uid:
                    with st.container(border=True, key="card_admin_temp"):
                        st.markdown("**Temporary password**")
                        st.code(temp[1], language=None)
                        st.caption("Give it to them by phone or in person, not by email. It is shown only now. "
                                   "They must choose their own password when they sign in.")
                        st.button("Done, hide it", key="adm_temp_done", icon=":material/visibility_off:",
                                  on_click=lambda: st.session_state.pop("adm_temp", None))

                with st.container(horizontal=True, gap="small"):
                    with st.popover("Reset password", icon=":material/lock_reset:", disabled=self_ or not active,
                                    help="Change your own password on the Account page." if self_ else None):
                        st.write("This sets a temporary password and signs the account out everywhere. "
                                 "The user must choose a new password when they sign in.")
                        st.button("Yes, reset the password", key=f"adm_reset_{uid}", type="primary",
                                  on_click=reset_password, args=(uid,))
                    with st.popover("Turn off account" if active else "Turn on account",
                                    icon=":material/block:" if active else ":material/check_circle:", disabled=self_,
                                    help="You cannot turn off your own account." if self_ else None):
                        st.write("They will be signed out and cannot sign in until an admin turns the account back "
                                 "on. Nothing is deleted." if active else "They can sign in again with their password.")
                        st.button("Yes, turn it off" if active else "Yes, turn it on", key=f"adm_active_{uid}",
                                  type="primary", on_click=set_active, args=(uid, not active))
                    with st.popover("Remove admin role" if is_admin else "Make admin",
                                    icon=":material/admin_panel_settings:", disabled=self_,
                                    help="Another admin must change your own role." if self_ else None):
                        st.write("They keep their account and answers, but lose the Admin page." if is_admin else
                                 "They will see every NGO's details, answers and scores, and can manage accounts.")
                        st.button("Yes, remove the admin role" if is_admin else "Yes, make admin",
                                  key=f"adm_role_{uid}", type="primary", on_click=set_role,
                                  args=(uid, "ngo" if is_admin else "admin"))
                    st.button("Sign out everywhere", key=f"adm_signout_{uid}", icon=":material/logout:",
                              on_click=sign_out_everywhere, args=(uid,), disabled=self_)
                    with st.popover("Erase account", icon=":material/delete_forever:", disabled=self_ or is_admin,
                                    help="Admins cannot be erased here. Remove the admin role first." if is_admin
                                    else None):
                        st.write("Only when the person has asked in writing to withdraw consent or erase their data. "
                                 "This permanently deletes the account, organisation details, answers, results, "
                                 "plans, Expert-Guided requests and uploaded documents. It cannot be undone. A record "
                                 "that consent was withdrawn is kept as proof, without their details.")
                        st.text_input("Type their email ID to confirm", key=f"adm_erase_confirm_{uid}",
                                      placeholder=u["email"])
                        st.button("Erase permanently", key=f"adm_erase_{uid}", type="primary",
                                  on_click=erase_account, args=(uid, u["email"]))
                    if not latest.empty and uid in set(latest["user_id"]):
                        if st.button("Open Score dashboard", key=f"adm_dash_{uid}", icon=":material/insights:"):
                            open_dashboard(uid)

# ---------- Common gaps ----------
with common:
    gform = st.segmented_control("Form", ["detailed", "quick", "first", "guided"],
                                 format_func=lambda k: ui.FORMS[k]["name"],
                                 default="detailed", required=True, key="admin_gap_form")
    gaps = pd.DataFrame(db.admin_latest_gaps(gform))
    gaps = gaps[gaps["user_id"].isin(ngo_ids)] if not gaps.empty else gaps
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
            st.dataframe(top[["Parameter", "Text", "NGOs"]], hide_index=True, placeholder="", alt="Most common gaps")

    if gform != "first":
        mods = pd.DataFrame(db.admin_latest_module_scores())
        mods = (mods[(mods["form"] == gform) & mods["percent"].notna() & mods["user_id"].isin(ngo_ids)]
                if not mods.empty else mods)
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
                with st.container(horizontal=True, vertical_alignment="center"):
                    for k, s in seen.items():
                        st.metric(ui.FORMS[k]["name"], f"{float(s['overall']):g}%", border=True,
                                  help=f"Submitted {s['submitted_at']:%d %b %Y}")
                    if st.button("Open Score dashboard", key="adm_one_dash", type="primary",
                                 icon=":material/insights:"):
                        open_dashboard(int(uid))
                latest_detail = seen.get("guided") or seen.get("detailed") or seen.get("quick") or seen.get("first")
                g = pd.DataFrame(db.submission_gaps(latest_detail["id"]))
                if not g.empty:
                    st.markdown(f"**Gaps in latest {ui.FORMS[latest_detail['form']]['name']}**")
                    g["Text"] = g["question_id"].map(ui.QUESTION_TEXT)
                    st.dataframe(g[["question_id", "Text", "reason", "proof_failed"]], hide_index=True, placeholder="",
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
                st.dataframe(answers, hide_index=True, placeholder="", alt="All answers and key details of the selected NGO")
                st.download_button("Download this NGO's answers (CSV)", csv(answers), f"answers_{uid}.csv",
                                   "text/csv", icon=":material/download:")

# ---------- Expert-Guided: requests, reports, the NGO's documents ----------
with expert:
    reqs = pd.DataFrame(db.admin_assist_requests())
    if reqs.empty:
        st.info("No NGO has asked for the Expert-Guided Assessment yet.")
    else:
        show_req = st.segmented_control("Show", ["open", "all"], required=True, default="open", key="adm_g_show",
                                        format_func={"open": "Open requests", "all": "All requests"}.get)
        rv = (reqs[reqs["status"].isin(guided.OPEN)] if show_req == "open" else reqs).reset_index(drop=True)
        if rv.empty:
            st.info("No open request. Choose “All requests” to see closed ones.")
        else:
            call = [f"{guided.show(d)}, {sl}" if by == "Phone" and pd.notna(d) else "By email"
                    for by, d, sl in zip(rv["contact_by"], rv["call_date"], rv["slot"])]
            table = pd.DataFrame({
                "Organisation": rv["org_name"], "Contact": rv["name"], "Email ID": rv["email"], "Phone": rv["phone"],
                "Status": rv["status"].map(REQUEST_STATUS), "First call": call, "Note": rv["note"].fillna(""),
                "Asked on": pd.to_datetime(rv["asked_at"])})
            keep_selection("adm_g_table", rv["id"])
            st.caption("Choose a row to accept or close the request, add reports and see the NGO's documents.")
            ev = st.dataframe(table, hide_index=True, placeholder="", on_select="rerun", selection_mode="single-row",
                              key="adm_g_table", alt="Expert-Guided requests, newest first",
                              column_config={"Asked on": st.column_config.DatetimeColumn(format="DD MMM YYYY"),
                                             "Note": st.column_config.TextColumn(width="large")})
            r = picked_row(ev, rv)
            if r is not None:
                rid, uid, status = int(r["id"]), int(r["user_id"]), r["status"]
                with st.container(border=True, key="card_admin_guided"):
                    st.subheader(ui.md(r["org_name"]), anchor=False)
                    st.caption(f"{ui.md(r['name'])} · {ui.md(r['email'])} · {ui.md(r['phone'])}")
                    st.badge(REQUEST_STATUS[status], color={"interested": "orange", "accepted": "green"}.get(status,
                                                                                                             "gray"))
                    msg = st.session_state.get("adm_g_msg")
                    if msg and msg[0] == uid:
                        if msg[1].startswith("error:"):
                            st.error(msg[1][6:], icon=":material/error:")
                        else:
                            st.success(msg[1], icon=":material/check_circle:")
                    with st.container(horizontal=True, gap="small"):
                        if status == "interested":
                            with st.popover("Accept request", icon=":material/check_circle:", type="primary"):
                                st.write("Accept after the scope and fee are agreed. The NGO can then open the "
                                         "Expert-Guided Assessment, with its Detailed diagnostic answers carried "
                                         "over, and upload documents.")
                                st.button("Yes, accept", key=f"adm_g_accept_{rid}", type="primary",
                                          on_click=assist_status, args=(rid, uid, "accepted"))
                        if status in guided.OPEN:
                            with st.popover("Close request", icon=":material/do_not_disturb_on:"):
                                st.write("The NGO can no longer change its Expert-Guided answers or upload "
                                         "documents. Reports and results stay available. Nothing is deleted.")
                                st.button("Yes, close it", key=f"adm_g_close_{rid}", type="primary",
                                          on_click=assist_status, args=(rid, uid, "closed"))

                    st.markdown("**Reports for the NGO**")
                    for d in db.documents(uid, "report"):
                        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                            st.download_button(f"{d['ref']}: {ui.md(d['name'])}", lambda i=d["id"], o=uid: ui.doc_bytes(i, o),
                                               file_name=d["name"], icon=":material/description:", type="tertiary",
                                               on_click="ignore", key=f"adm_rep_dl_{d['id']}")
                            st.caption(f"{guided.size_text(d['size'])} · {d['created_at']:%d %b %Y}", width="content")
                            st.button("Remove", key=f"adm_rep_rm_{d['id']}", type="tertiary", icon=":material/close:",
                                      on_click=remove_report, args=(d["id"], uid))
                    if status != "closed":
                        up_key = f"adm_rep_{uid}_{st.session_state.get(f'adm_rep_n_{uid}', 0)}"
                        c1, c2 = st.columns([1, 2], vertical_alignment="bottom")
                        with c1:
                            st.selectbox("Report", guided.REPORT_TITLES, index=None, placeholder="Choose",
                                         key=f"adm_rep_title_{uid}")
                        with c2:
                            st.file_uploader("File", type=guided.UPLOAD_TYPES, key=up_key,
                                             max_upload_size=guided.MAX_BYTES // (1024 * 1024))
                        st.button("Add report", key=f"adm_rep_add_{uid}", icon=":material/upload:",
                                  on_click=add_report, args=(uid, up_key))

                    docs = db.documents(uid, "upload")
                    st.markdown(f"**Documents uploaded by the NGO** ({len(docs)})")
                    if not docs:
                        st.caption("No documents yet.")
                    for d in docs:
                        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                            st.download_button(ui.md(d["name"]), lambda i=d["id"], o=uid: ui.doc_bytes(i, o),
                                               file_name=d["name"], icon=":material/description:", type="tertiary",
                                               on_click="ignore", key=f"adm_up_dl_{d['id']}")
                            st.caption(f"{d['ref']} · {ui.QUESTION_TEXT.get(d['ref'], '')[:80]} · "
                                       f"{guided.size_text(d['size'])}", width="stretch")

# ---------- Activity: every admin change ----------
with activity:
    log = pd.DataFrame(db.admin_activity())
    if log.empty:
        st.info("No admin changes yet.")
    else:
        log["action"] = log["action"].map(ACTIONS).fillna(log["action"])
        st.dataframe(log[["created_at", "admin", "action", "org_name", "email", "detail"]], hide_index=True, placeholder="",
                     alt="Admin changes, newest first",
                     column_config={"created_at": st.column_config.DatetimeColumn("When", format="DD MMM YYYY, HH:mm"),
                                    "admin": "By", "action": "Change", "org_name": "Organisation",
                                    "email": "Email ID", "detail": "Detail"})
        st.download_button("Activity (CSV)", csv(log), "admin_activity.csv", "text/csv", icon=":material/download:")
