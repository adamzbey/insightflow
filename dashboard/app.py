"""InsightFlow dashboard (Streamlit): ad spend, video views, CRM leads and booked calls in one place.

Local (tables from local/run_local.py):   DATA_SOURCE=local streamlit run dashboard/app.py
AWS (gold tables in Redshift Serverless): DATA_SOURCE=redshift WAREHOUSE_WORKGROUP=insightflow WAREHOUSE_DB=insightflow ...
"""
import hmac
import os
import time

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="InsightFlow", page_icon="📈", layout="wide")
SRC = os.getenv("DATA_SOURCE", "local")
GOLD = os.getenv("GOLD_PATH", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "local", "output", "gold"))
NAMES = {"facebook_paid_ads": "Facebook", "youtube_paid_ads": "YouTube", "tiktok_paid_ads": "TikTok", "other": "Other"}
COLORS = {"Facebook": "#257de0", "YouTube": "#f47230", "TikTok": "#00b894", "Other": "#9c9c9c"}
BLUES = ["#eaf2fc", "#a9cbf4", "#257de0", "#0f3f78"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ------------------------------------------------------------------ sign-in (the AWS address is public, the data is not)
def sign_in():
    password = os.getenv("DASHBOARD_PASSWORD", "")
    if SRC == "local" or st.session_state.get("ok"):
        return
    if not password:
        st.error("DASHBOARD_PASSWORD is not set, so the dashboard stays closed.")
        st.stop()
    given = st.text_input("Password", type="password")
    if given and hmac.compare_digest(given.encode(), password.encode()):
        st.session_state["ok"] = True
        st.rerun()
    if given:
        time.sleep(1)
        st.error("Wrong password")
    st.stop()


sign_in()


# ------------------------------------------------------------------ data access
def redshift(sql):
    import warehouse
    columns, rows = warehouse.query(sql, os.environ["WAREHOUSE_WORKGROUP"], os.environ["WAREHOUSE_DB"])
    df = pd.DataFrame(rows, columns=[c for c, _ in columns])
    for c, kind in columns:
        if kind in ("numeric", "float8", "int4", "int8"):      # an empty or all-empty column would arrive as text
            df[c] = pd.to_numeric(df[c])
        elif kind == "bool":
            df[c] = df[c].astype(bool)
    return df


@st.cache_data(ttl=900, show_spinner="Loading data...")
def load(table, dates=()):
    df = pd.read_parquet(os.path.join(GOLD, table)) if SRC == "local" else redshift(f"SELECT * FROM gold.{table}")
    for c in dates:
        df[c] = pd.to_datetime(df[c], format="ISO8601" if SRC != "local" else None)
    if "channel" in df:
        df["channel"] = df["channel"].map(NAMES).fillna("Other")
    return df


def money(x):
    return "n/a" if pd.isna(x) else f"${x:,.0f}" if abs(x) >= 1000 else f"${x:,.2f}"


def show(fig, where=st, **layout):
    fig.update_layout(margin=dict(l=8, r=8, t=48, b=8), legend_title_text="", bargap=.35, plot_bgcolor="white", **layout)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#ececec")
    where.plotly_chart(fig, width="stretch")


def by_channel(kind, df, **kw):
    return kind(df, color="channel", color_discrete_map=COLORS, category_orders={"channel": list(COLORS)}, **kw)


day = load("mart_channel_daily", ["date"])
day["spend"] = day["spend"].astype(float)
bookings = load("fact_booking", ["booking_date", "booking_ts_local", "meeting_start"])
runs = load("ops_pipeline_run", ["finished_at"])

# ------------------------------------------------------------------ sidebar
st.sidebar.title("InsightFlow")
page = st.sidebar.radio("Page", ["Overview", "Bookings", "Channel attribution", "Booking times", "Meeting load",
                                 "Video engagement", "Leads and journey", "Pipeline health"])
window = day[day.in_cpb_window]
lo, hi = (day if window.empty else window)["date"].agg(["min", "max"])
picked = st.sidebar.date_input("Dates", (lo.date(), hi.date()), min_value=day["date"].min().date(), max_value=day["date"].max().date(),
                               help="Opens on the days that have both bookings and ad spend")
d0, d1 = (pd.Timestamp(picked[0]), pd.Timestamp(picked[1])) if len(picked) == 2 else (lo, hi)
channels = st.sidebar.multiselect("Channels", list(COLORS), default=list(COLORS),
                                  help="Other: leads and video views that name no ad channel")
st.sidebar.caption("Times are New York time. Rescheduled calls count once.")
if not runs.empty:
    st.sidebar.caption(f"Last run: {runs.finished_at.max():%d %b %Y %H:%M} UTC")
if SRC == "local":
    st.sidebar.warning("Simulated leads, bookings and video views. Not real customers.")
if st.sidebar.button("Refresh data"):
    st.cache_data.clear()
    st.rerun()

d = day[day.date.between(d0, d1) & day.channel.isin(channels)]
b = bookings[bookings.is_campaign & ~bookings.is_reschedule & bookings.booking_date.between(d0, d1) & bookings.channel.isin(channels)]
# Until one day has both bookings and spend, show the totals with "n/a" as the cost: older spend did not buy new bookings.
costed = d[(d.channel != "Other") & (d.in_cpb_window | window.empty)]
cost = costed.groupby("channel", as_index=False).agg(spend=("spend", "sum"), bookings=("bookings", "sum"), leads=("leads", "sum"))
cost["cpb"] = (cost.spend / cost.bookings).where((cost.bookings > 0) & (not window.empty))
TOTAL_CPB = cost.spend.sum() / cost.bookings.sum() if cost.bookings.sum() and not window.empty else float("nan")


def cost_tiles():
    t = st.columns(3)
    t[0].metric("Total bookings", f"{cost.bookings.sum():,.0f}")
    t[1].metric("Total spend", money(cost.spend.sum()))
    t[2].metric("Average cost per booking", money(TOTAL_CPB))


def daily_lines(where=st):
    per = b.groupby(["booking_date", "channel"]).size().unstack(fill_value=0).reindex(pd.date_range(d0, d1), fill_value=0)
    per = per.rename_axis("date").reset_index().melt("date", var_name="channel", value_name="bookings")
    show(by_channel(px.line, per, x="date", y="bookings", markers=True, title="Bookings per day"), where, hovermode="x unified")
    return per


def cost_bar(where=st):
    show(by_channel(px.bar, cost.sort_values("cpb"), x="channel", y="cpb", title="Cost per booking by channel",
                    text=cost.sort_values("cpb").cpb.map(money), labels={"cpb": "USD"}), where, showlegend=False)


def table(df, **names):
    st.dataframe(df.rename(columns=names), hide_index=True, width="stretch")


# ================================================================== pages
if page == "Overview":
    st.title("From ad spend to booked calls")
    cost_tiles()
    left, right = st.columns(2)
    daily_lines(left)
    cost_bar(right)
    st.subheader("What each channel delivered")
    f = d.groupby("channel", as_index=False)[["video_viewers", "leads", "bookings"]].sum()
    f = f.melt("channel", var_name="stage", value_name="people")
    f["stage"] = f.stage.map({"video_viewers": "Video viewers", "leads": "New leads", "bookings": "Booked calls"})
    show(by_channel(px.bar, f, x="stage", y="people", barmode="group", text_auto=True, title="Viewers, leads and bookings"))
    st.caption("Viewers are counted per day, so someone who returns on another day counts again.")

elif page == "Bookings":
    st.title("Bookings")
    cost_tiles()
    grain = st.segmented_control("Show", ["Daily", "Weekly"], default="Daily")
    if grain == "Weekly":
        wk = b.assign(week=b.booking_date.dt.to_period("W").dt.start_time).groupby(["week", "channel"], as_index=False).size()
        show(by_channel(px.line, wk, x="week", y="size", markers=True, title="Bookings per week (weeks start Monday)", labels={"size": "bookings"}), hovermode="x unified")
        per = None
    else:
        per = daily_lines()
    run = b.groupby(["booking_date", "channel"]).size().unstack(fill_value=0).reindex(pd.date_range(d0, d1), fill_value=0).cumsum()
    run = run.rename_axis("date").reset_index().melt("date", var_name="channel", value_name="bookings")
    show(by_channel(px.area, run, x="date", y="bookings", title="Cumulative bookings"), hovermode="x unified")
    if per is not None:
        st.subheader("Daily comparison")
        st.dataframe(per.assign(date=per.date.dt.date).pivot(index="date", columns="channel", values="bookings").sort_index(ascending=False), width="stretch")

elif page == "Channel attribution":
    st.title("Channel attribution")
    cost_tiles()
    st.subheader("Leaderboard")
    table(cost.sort_values("bookings", ascending=False).assign(spend=lambda x: x.spend.map(money), cpb=lambda x: x.cpb.map(money)),
          channel="Source", spend="Spend", bookings="Total bookings", leads="New leads", cpb="Cost per booking")
    left, right = st.columns(2)
    cost_bar(left)
    camp = b.groupby(["utm_campaign", "channel"], as_index=False).size().sort_values("size")
    show(by_channel(px.bar, camp, x="size", y="utm_campaign", orientation="h", text_auto=True, title="Bookings by UTM campaign",
                    labels={"size": "bookings", "utm_campaign": ""}), right, yaxis_type="category", yaxis_categoryorder="total ascending")   # campaign ids are names, not numbers
    wk = costed.assign(week=costed.date.dt.to_period("W").dt.start_time.dt.strftime("%d %b")).groupby(["channel", "week"], sort=False)[["spend", "bookings"]].sum()
    grid = (wk.spend / wk.bookings.where((wk.bookings > 0) & (not window.empty))).unstack()
    show(px.imshow(grid, color_continuous_scale=BLUES, text_auto=".0f", aspect="auto", title="Cost per booking by channel and week (USD)",
                   labels={"x": "week starting", "y": "", "color": "USD"}))
    st.caption("Ad spend arrives per channel, not per campaign, so a cost per campaign would be a guess. The heatmap uses weeks instead.")

elif page == "Booking times":
    st.title("When people book")
    grid = b.groupby(["booking_weekday", "booking_hour"]).size().unstack(fill_value=0).reindex(WEEKDAYS, fill_value=0).reindex(columns=range(24), fill_value=0)
    show(px.imshow(grid, color_continuous_scale=BLUES, aspect="auto", title="Bookings by hour and weekday (New York time)",
                   labels={"x": "hour", "y": "", "color": "bookings"}), xaxis_dtick=2)
    left, right = st.columns(2)
    hours = b.groupby(["booking_hour", "channel"], as_index=False).size()
    show(by_channel(px.bar, hours, x="booking_hour", y="size", title="Bookings by hour", labels={"size": "bookings", "booking_hour": "hour"}), left)
    wd = b.booking_weekday.value_counts().reindex(WEEKDAYS, fill_value=0).rename_axis("weekday").reset_index(name="bookings")
    pie = px.pie(wd, names="weekday", values="bookings", title="Bookings by day of week", category_orders={"weekday": WEEKDAYS},
                 color_discrete_sequence=["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"])
    show(pie.update_traces(textinfo="label+percent", sort=False, marker_line=dict(color="white", width=2)), right, showlegend=False)

elif page == "Meeting load":
    st.title("Meeting load per employee")
    st.caption("All Calendly meetings, not only the ad campaigns. Canceled meetings are left out. The date and channel filters do not apply here.")
    m = load("mart_meeting_load_weekly", ["week_start"])
    if m.empty:
        st.info("No meetings yet.")
        st.stop()
    weeks = (m.week_start.max() - m.week_start.min()).days // 7 + 1
    e = m.groupby(["employee_id", "employee_name"], as_index=False).meetings.agg(total="sum", busiest="max")
    e["avg"] = e.total / weeks
    t = st.columns(3)
    t[0].metric("Total meetings", f"{e.total.sum():,}")
    t[1].metric("Most meetings (one employee)", f"{e.total.max():,}")
    t[2].metric("Fewest meetings (one employee)", f"{e.total.min():,}")
    show(px.bar(e.sort_values("avg"), x="avg", y="employee_name", orientation="h", text_auto=".1f", title=f"Average meetings per week, over {weeks} weeks",
                labels={"avg": "meetings per week", "employee_name": ""}, color_discrete_sequence=["#257de0"]), height=max(450, 24 * len(e) + 100), yaxis_dtick=1)
    who = st.selectbox("Weekly trend for", e.sort_values("total", ascending=False).employee_name)
    show(px.line(m[m.employee_name == who].sort_values("week_start"), x="week_start", y="meetings", markers=True, title=f"{who}: meetings per week",
                 color_discrete_sequence=["#257de0"]), yaxis_rangemode="tozero")
    table(e.drop(columns="employee_id").sort_values("total", ascending=False).round(1), employee_name="Employee", total="Total meetings", busiest="Busiest week", avg="Average per week")

elif page == "Video engagement":
    st.title("Video engagement (Wistia)")
    st.caption("Lifetime numbers for each video. The date and channel filters apply to the viewer charts only.")
    media = load("dim_media")
    for r in media.sort_values("play_count", ascending=False).itertuples():
        st.subheader(r.name)
        t = st.columns(5)
        t[0].metric("Plays", f"{r.play_count:,}")
        t[1].metric("Play rate", f"{r.play_rate:.0%}")
        t[2].metric("Hours watched", f"{r.hours_watched:,.0f}")
        t[3].metric("Average watched", f"{r.engagement:.0%}")
        t[4].metric("Visitors", f"{r.visitors:,}")
    v = load("fact_media_engagement", ["view_date"])
    v = v[v.view_date.between(d0, d1) & v.channel.isin(channels)]
    left, right = st.columns(2)
    per = v.groupby(["view_date", "channel"], as_index=False).size()
    show(by_channel(px.line, per, x="view_date", y="size", title="Viewing sessions per day", labels={"size": "sessions", "view_date": "date"}), left, hovermode="x unified")
    depth = pd.cut(v.percent_viewed, [-.01, .25, .5, .75, 1], labels=["Under 25%", "25-50%", "50-75%", "Over 75%"]).value_counts(sort=False)
    show(px.bar(depth.rename_axis("watched").reset_index(name="sessions"), x="watched", y="sessions", text_auto=True, title="How much of the video people watch",
                color_discrete_sequence=["#257de0"]), right)

elif page == "Leads and journey":
    st.title("From viewer to lead to booked call")
    st.caption("People are matched across Wistia, Close and Calendly by email address. The date filter uses each person's first activity.")
    j = load("mart_lead_journey", ["first_watched_at", "lead_created_at", "first_booked_at"])
    seen = j[["first_watched_at", "lead_created_at", "first_booked_at"]].min(axis=1).dt.tz_localize(None).dt.normalize()
    j = j[seen.between(d0, d1) & j.channel.isin(channels)]
    t = st.columns(4)
    lead = j[j.lead_created_at.notna()]
    t[0].metric("People known by email", f"{len(j):,}")
    t[1].metric("Leads", f"{len(lead):,}")
    t[2].metric("Leads who booked", f"{lead.first_booked_at.notna().mean():.0%}" if len(lead) else "n/a")
    wait = lead.hours_lead_to_booking[lead.hours_lead_to_booking >= 0].median()
    t[3].metric("Median time to book", "n/a" if pd.isna(wait) else f"{wait:.1f} h")
    left, right = st.columns(2)
    w = j[j.best_percent_viewed.notna()]
    if w.empty:
        left.markdown("**Do people who watch more go further?**")
        left.info("Not measurable yet: no video viewer in this selection left an email address, so views cannot be linked to leads or bookings.")
    else:
        w = w.assign(watched=pd.cut(w.best_percent_viewed, [-.01, .25, .5, .75, 1], labels=["Under 25%", "25-50%", "50-75%", "Over 75%"]))
        w = w.groupby("watched", observed=False).agg(lead=("lead_created_at", lambda s: s.notna().mean()), call=("first_booked_at", lambda s: s.notna().mean())).reset_index()
        w = w.rename(columns={"lead": "Became a lead", "call": "Booked a call"}).melt("watched", var_name="outcome", value_name="share")
        show(px.bar(w, x="watched", y="share", color="outcome", barmode="group", text_auto=".0%", title="Do people who watch more go further?",
                    labels={"watched": "most of the video watched", "share": ""}, color_discrete_sequence=["#257de0", "#f47230"]), left, yaxis_tickformat=".0%")
    o = lead.groupby("lead_owner", as_index=False).agg(leads=("lead_id", "count"), booked=("first_booked_at", "count"))
    o = o.rename(columns={"leads": "Leads", "booked": "Booked"}).melt("lead_owner", var_name="what", value_name="count")
    show(px.bar(o, x="lead_owner", y="count", color="what", barmode="group", text_auto=True, title="Leads and bookings per owner",
                labels={"lead_owner": "", "count": ""}, color_discrete_sequence=["#257de0", "#f47230"]), right)
    st.subheader("How well the three systems match")
    r = load("mart_match_rate").sort_values("source")
    r = r.assign(source=r.source.map({"wistia": "Wistia viewers", "close": "Close leads", "calendly": "Calendly invitees"}), pct_matched=r.pct_matched.map("{:.1f}%".format))
    table(r, source="System", people="People", with_email="Known by email", matched="Also in another system", pct_matched="Match rate")
    st.caption("All dates and channels. Many video viewers are anonymous, so they cannot be matched. They still count in the channel and day numbers.")
    st.subheader("Latest leads")
    recent = lead.sort_values("lead_created_at", ascending=False).head(50)
    recent = recent.assign(best_percent_viewed=(recent.best_percent_viewed * 100).round(), booked=recent.first_booked_at.notna())
    table(recent[["lead_created_at", "email_masked", "channel", "lead_owner", "best_percent_viewed", "booked"]], lead_created_at="Created (UTC)",
          email_masked="Email", channel="Channel", lead_owner="Owner", best_percent_viewed="% watched", booked="Booked")

else:
    st.title("Pipeline health")
    r = runs.sort_values("finished_at", ascending=False)
    days = sorted(set(pd.to_datetime(r.process_date).dt.date), reverse=True)
    streak = 0
    while streak < len(days) and (days[0] - days[streak]).days == streak:
        streak += 1
    t = st.columns(3)
    t[0].metric("Days in a row with a successful run", streak, help="The project asks for 3")
    t[1].metric("Rows set aside in the last run", f"{r.quarantined.iloc[0]:,}")
    t[2].metric("Bookings loaded", f"{r.bookings.iloc[0]:,}")
    newest = pd.to_datetime(r.newest_spend_date.iloc[0], errors="coerce")
    if pd.isna(newest) or (pd.to_datetime(r.process_date.iloc[0]) - newest).days > 2:
        st.warning(f"Ad spend is behind: the newest day is {'none' if pd.isna(newest) else newest.date()}. Cost per booking stops at that day.")
    table(r[["process_date", "finished_at", "leads", "bookings", "video_events", "spend_rows", "newest_spend_date", "quarantined"]], process_date="Day", finished_at="Finished (UTC)",
          leads="Leads", bookings="Bookings", video_events="Video sessions", spend_rows="Spend rows", newest_spend_date="Spend up to", quarantined="Rows set aside")
