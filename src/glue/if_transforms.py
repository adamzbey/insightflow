"""All business logic, in PySpark. The Glue jobs and local/run_local.py both call these functions,
so what is tested on a laptop is what runs in AWS.

Silver = cleaned rows, one row per real-world thing.  Gold = star schema + dashboard tables.
Everything is rebuilt from raw on every run, so a re-run can never double-count.
"""
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

OTHER = "other"
UTC = "UTC"


# ---------------------------------------------------------------- helpers
def read_json(spark: SparkSession, path: str, schema: str) -> DataFrame:
    """Read JSON lines with a fixed schema. A source that has not delivered yet gives an empty table."""
    try:
        return spark.read.schema(schema).json(path)
    except Exception as e:   # noqa: BLE001
        if "PATH_NOT_FOUND" in str(e) or "Path does not exist" in str(e):
            return spark.createDataFrame([], schema)
        raise


def latest(df: DataFrame, keys, *order) -> DataFrame:
    w = Window.partitionBy(*keys).orderBy(*order)
    return df.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")


def ts(col):
    return F.to_timestamp(F.col(col) if isinstance(col, str) else col)


def clean_email(col):
    e = F.lower(F.trim(F.col(col)))
    return F.when(e.rlike(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"), e)


def last_part(col):
    return F.element_at(F.split(F.col(col), "/"), -1)


def mask_email(col):
    """jane.doe@site.com -> j***@site.com"""
    return F.when(F.col(col).isNotNull(), F.concat(F.substring(col, 1, 1), F.lit("***@"), F.element_at(F.split(F.col(col), "@"), -1)))


def channel_from_text(cfg, *cols):
    """First column whose text names a channel wins (utm_source, funnel name, video title...)."""
    out = F.lit(None).cast("string")
    for c in reversed(cols):
        for channel, pattern in cfg["channel_patterns"].items():
            out = F.when(F.col(c).rlike(pattern), F.lit(channel)).otherwise(out)
    return out


def split_bad(df: DataFrame, table: str, rules: dict):
    """rules: reason -> condition that makes a row bad. Returns (good rows, quarantined rows)."""
    reason = F.coalesce(*[F.when(F.coalesce(cond, F.lit(True)), F.lit(r)) for r, cond in rules.items()])
    marked = df.withColumn("dq_reason", reason)
    bad = marked.filter("dq_reason is not null").select(
        F.lit(table).alias("table_name"), "dq_reason", F.to_json(F.struct(*df.columns)).alias("row_json"))
    return marked.filter("dq_reason is null").drop("dq_reason"), bad


# ---------------------------------------------------------------- raw schemas
CRM = """event_id string, action string, event_at string, lead_id string, display_name string, status_label string,
 date_created string, created_by_name string, funnel string, lead_email string, lead_owner string,
 owner_status string, enriched_at string"""
CALENDLY = """received_at string, body struct<
 created_at:string, event:string, payload:struct<
  uri:string, email:string, name:string, created_at:string, status:string, rescheduled:boolean, old_invitee:string, timezone:string,
  cancellation:struct<canceled_by:string,reason:string,canceler_type:string>,
  tracking:struct<utm_campaign:string,utm_source:string,utm_medium:string,utm_content:string,utm_term:string>,
  scheduled_event:struct<uri:string,name:string,event_type:string,start_time:string,end_time:string,status:string,
   event_memberships:array<struct<user:string,user_email:string,user_name:string>>>>>"""
MEDIA = """media_id string, snapshot_date string, name string, duration double, created_at string, updated_at string,
 load_count bigint, play_count bigint, play_rate double, hours_watched double, engagement double, visitors bigint"""
BY_DATE = "media_id string, snapshot_date string, date string, load_count bigint, play_count bigint, hours_watched double"
EVENTS = """event_key string, visitor_key string, received_at string, media_id string, media_name string, percent_viewed double,
 embed_url string, email string, ip string, org string, country string, region string, city string"""
RUNS = """run_id string, process_date string, finished_at string, leads bigint, bookings bigint, video_events bigint,
 spend_rows bigint, quarantined bigint, newest_spend_date string"""
SPEND = "date string, channel string, spend double, file_date string"


# ---------------------------------------------------------------- raw -> silver
def build_silver(spark, lake: str, cfg: dict):
    """Returns ({table: DataFrame}, quarantine DataFrame)."""
    out, bad = {}, []

    # CRM: the Lambda already merged each lead with its owner. History keeps every version.
    crm = read_json(spark, f"{lake}/target/crm_history/", CRM)
    crm = crm.withColumn("event_at", ts("event_at")).withColumn("created_at", ts("date_created")) \
        .withColumn("enriched_at", ts("enriched_at")).withColumn("lead_email", clean_email("lead_email"))
    crm, b = split_bad(crm, "crm_lead_version", {
        "missing lead_id": F.col("lead_id").isNull(), "missing or bad event time": F.col("event_at").isNull()})
    bad.append(b)
    out["crm_lead_version"] = latest(crm, ["event_id"], F.desc("enriched_at")).select(
        "event_id", "lead_id", "action", "event_at", "display_name", "lead_email", "lead_owner", "owner_status",
        "funnel", "status_label", "created_at", "enriched_at")

    # Calendly: created and canceled events for the same invitee fold into one booking row.
    cal = read_json(spark, f"{lake}/raw/calendly_events/", CALENDLY) \
        .filter(F.col("body.event").isin("invitee.created", "invitee.canceled"))
    p, e = "body.payload.", "body.payload.scheduled_event."
    cal = cal.select(
        last_part(p + "uri").alias("booking_id"), last_part(e + "uri").alias("meeting_id"),
        last_part(e + "event_type").alias("event_type_id"), F.col(e + "name").alias("event_name"),
        clean_email(p + "email").alias("email"), F.col(p + "name").alias("invitee_name"),
        ts(p + "created_at").alias("booked_at"), ts(e + "start_time").alias("meeting_start"), ts(e + "end_time").alias("meeting_end"),
        (F.col("body.event") == "invitee.canceled").alias("is_canceled"),
        F.coalesce(F.col(p + "rescheduled"), F.lit(False)).alias("was_moved"),
        F.col(p + "old_invitee").isNotNull().alias("is_reschedule"),
        *[F.col(f"{p}tracking.{u}").alias(u) for u in ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term")],
        F.col(e + "event_memberships").alias("hosts"), ts("body.created_at").alias("event_at"))
    cal, b = split_bad(cal, "calendly_booking", {
        "missing booking id": F.col("booking_id").isNull(), "missing or bad booking time": F.col("booked_at").isNull(),
        "missing event type": F.col("event_type_id").isNull(), "missing meeting time": F.col("meeting_start").isNull()})
    bad.append(b)
    cal = cal.withColumn("first_event_at", F.min("event_at").over(Window.partitionBy("booking_id")))
    # "canceled" is final for an invitee, so it wins even when it arrives before "created"
    cal = latest(cal, ["booking_id"], F.desc("is_canceled"), F.desc("event_at"))
    out["calendly_booking"] = cal.drop("hosts")
    out["calendly_meeting_host"] = cal.select("meeting_id", "meeting_start", "is_canceled", F.explode("hosts").alias("h")).filter("h.user is not null") \
        .groupBy("meeting_id", last_part("h.user").alias("employee_id")) \
        .agg(F.first("h.user_name").alias("employee_name"), F.max("meeting_start").alias("meeting_start"),
             F.min("is_canceled").alias("is_canceled"))      # a group meeting stands while anyone still attends

    # Wistia
    media = read_json(spark, f"{lake}/raw/wistia_media/", MEDIA).drop("dt")
    media, b = split_bad(media, "wistia_media", {"missing media id": F.col("media_id").isNull()})
    bad.append(b)
    out["wistia_media"] = latest(media, ["media_id"], F.desc("snapshot_date")) \
        .withColumn("created_at", ts("created_at")).withColumn("updated_at", ts("updated_at"))
    daily = read_json(spark, f"{lake}/raw/wistia_by_date/", BY_DATE).withColumn("stat_date", F.to_date("date"))
    daily, b = split_bad(daily, "wistia_media_daily", {
        "missing or bad date": F.col("stat_date").isNull(),
        "negative count": F.least(F.coalesce("load_count", F.lit(0)), F.coalesce("play_count", F.lit(0))) < 0})
    bad.append(b)
    out["wistia_media_daily"] = latest(daily, ["media_id", "stat_date"], F.desc("snapshot_date")) \
        .select("media_id", "stat_date", "load_count", "play_count", "hours_watched")
    ev = read_json(spark, f"{lake}/raw/wistia_events/", EVENTS).drop("dt") \
        .withColumn("received_at", ts("received_at")).withColumn("email", clean_email("email"))
    ev, b = split_bad(ev, "wistia_engagement", {
        "missing event key": F.col("event_key").isNull(), "missing or bad time": F.col("received_at").isNull(),
        "percent_viewed outside 0-1": ~F.coalesce("percent_viewed", F.lit(0.0)).between(0, 1)})
    bad.append(b)
    ev = latest(ev, ["event_key"], F.desc("received_at")) \
        .withColumn("utm_source", F.regexp_extract(F.coalesce("embed_url", F.lit("")), r"[?&]utm_source=([^&#]+)", 1)) \
        .withColumn("utm_campaign", F.regexp_extract(F.coalesce("embed_url", F.lit("")), r"[?&]utm_campaign=([^&#]+)", 1))
    out["wistia_engagement"] = ev
    out["wistia_visitor"] = ev.groupBy("visitor_key").agg(
        F.max("email").alias("email"), F.max_by("ip", "received_at").alias("last_ip"),
        F.max_by("country", "received_at").alias("country"), F.min("received_at").alias("first_seen"),
        F.max("received_at").alias("last_seen"), F.count("*").alias("sessions"),
        F.max("percent_viewed").alias("best_percent_viewed"))

    # Spend: every file repeats the last 30 days, so the newest file wins for each day and channel.
    known = list(cfg["calendly_event_type_channels"].values())
    spend = read_json(spark, f"{lake}/raw/spend/", SPEND).withColumn("spend_date", F.to_date("date"))
    spend, b = split_bad(spend, "marketing_spend", {
        "missing or bad date": F.col("spend_date").isNull(), "unknown channel": ~F.col("channel").isin(known),
        "missing or negative spend": F.col("spend") < 0})
    bad.append(b)
    out["marketing_spend"] = latest(spend, ["spend_date", "channel"], F.desc("file_date")) \
        .select("spend_date", "channel", F.col("spend").cast("decimal(12,2)").alias("spend"))

    quarantine = bad[0]
    for b in bad[1:]:
        quarantine = quarantine.unionByName(b)
    return out, quarantine


# ---------------------------------------------------------------- silver -> gold
def build_gold(spark, s: dict, cfg: dict) -> dict:
    tz = cfg["timezone"]
    g = {}

    def local(col):          # session time zone is UTC; dashboards read New York time
        return F.from_utc_timestamp(F.col(col), tz)

    # ---- facts
    types = F.create_map(*[F.lit(x) for kv in cfg["calendly_event_type_channels"].items() for x in kv])
    b = s["calendly_booking"].withColumn("local_ts", local("booked_at"))
    g["fact_booking"] = b.select(
        "booking_id", "meeting_id", F.sha2("email", 256).alias("person_key"),
        F.to_date("local_ts").alias("booking_date"), F.col("local_ts").alias("booking_ts_local"),
        F.hour("local_ts").alias("booking_hour"),
        F.date_format("local_ts", "EEEE").alias("booking_weekday"),
        F.coalesce(types[F.col("event_type_id")], channel_from_text(cfg, "utm_source"), F.lit(OTHER)).alias("channel"),
        F.col("event_type_id").isin(list(cfg["calendly_event_type_channels"])).alias("is_campaign"),
        F.coalesce("utm_source", F.lit("(none)")).alias("utm_source"),
        F.coalesce("utm_medium", F.lit("(none)")).alias("utm_medium"),
        F.coalesce("utm_campaign", F.lit("(none)")).alias("utm_campaign"),
        "event_name", "booked_at", "meeting_start", "is_canceled", "is_reschedule")
    g["fact_ad_spend"] = s["marketing_spend"]
    g["fact_media_daily"] = s["wistia_media_daily"]

    media = s["wistia_media"].withColumn("channel", F.coalesce(channel_from_text(cfg, "name"), F.lit(OTHER)))
    g["dim_media"] = media.select("media_id", "name", "channel", "duration", "created_at", "load_count", "play_count",
                                  "play_rate", "hours_watched", "engagement", "visitors", "snapshot_date")
    g["fact_media_engagement"] = s["wistia_engagement"].join(
        media.select("media_id", F.col("channel").alias("media_channel")), "media_id", "left").select(
        "event_key", "visitor_key", "media_id", F.sha2("email", 256).alias("person_key"),
        F.to_date(local("received_at")).alias("view_date"), "received_at", "percent_viewed", "country",
        F.coalesce(channel_from_text(cfg, "utm_source"), "media_channel", F.lit(OTHER)).alias("channel"),
        F.when(F.col("utm_campaign") == "", "(none)").otherwise(F.col("utm_campaign")).alias("utm_campaign"))

    versions = s["crm_lead_version"]
    first = versions.groupBy("lead_id").agg(F.min("created_at").alias("created_at"))
    now = latest(versions.drop("created_at"), ["lead_id"], F.desc("event_at")).join(first, "lead_id")
    # an update can arrive while the owner file is unreadable: keep the last known email and owner
    known = versions.groupBy("lead_id").agg(F.max_by("lead_email", F.when(F.col("lead_email").isNotNull(), F.col("event_at"))).alias("known_email"),
                                            F.max_by("lead_owner", F.when(F.col("lead_owner").isNotNull(), F.col("event_at"))).alias("known_owner"))
    lead = now.join(known, "lead_id").withColumn("email", F.coalesce("lead_email", "known_email")) \
        .withColumn("lead_owner", F.coalesce("lead_owner", "known_owner"))
    g["dim_lead"] = lead.select(
        "lead_id", F.sha2("email", 256).alias("person_key"), "display_name", mask_email("email").alias("email_masked"),
        F.coalesce("lead_owner", F.lit("Not assigned")).alias("lead_owner"), "funnel", "status_label", "created_at",
        F.to_date(local("created_at")).alias("created_date"),
        F.coalesce(channel_from_text(cfg, "funnel"), F.lit(OTHER)).alias("channel"))
    w = Window.partitionBy("lead_id").orderBy("event_at", "event_id")
    g["fact_lead_owner_change"] = versions.withColumn("previous_owner", F.lag("lead_owner").over(w)) \
        .filter(F.col("lead_owner").isNotNull() & ~F.col("lead_owner").eqNullSafe(F.col("previous_owner"))) \
        .select("lead_id", "event_id", "event_at", "previous_owner", F.col("lead_owner").alias("new_owner"))

    hosts = s["calendly_meeting_host"]
    g["fact_meeting"] = hosts.withColumn("local_ts", local("meeting_start")).select(
        "meeting_id", "employee_id", "meeting_start", F.to_date("local_ts").alias("meeting_date"),
        F.to_date(F.date_trunc("week", "local_ts")).alias("week_start"), "is_canceled")
    g["dim_employee"] = hosts.groupBy("employee_id").agg(F.max_by("employee_name", "meeting_start").alias("employee_name"))

    # ---- shared dimensions: the same channel and calendar for every fact
    names = [(c, c.split("_")[0].title().replace("Youtube", "YouTube").replace("Tiktok", "TikTok"), True)
             for c in cfg["calendly_event_type_channels"].values()] + [(OTHER, "Other", False)]
    g["dim_channel"] = spark.createDataFrame(names, "channel string, channel_name string, is_paid boolean")
    used = None
    for table, col in (("fact_booking", "booking_date"), ("fact_ad_spend", "spend_date"), ("fact_media_engagement", "view_date"),
                       ("fact_media_daily", "stat_date"), ("fact_meeting", "meeting_date"), ("dim_lead", "created_date")):
        one = g[table].select(F.col(col).alias("date"))
        used = one if used is None else used.unionByName(one)
    span = used.agg(F.min("date").alias("lo"), F.max("date").alias("hi")).filter("lo is not null")
    g["dim_date"] = span.select(F.explode(F.sequence("lo", "hi")).alias("date")).select(
        "date", F.year("date").alias("year"), F.month("date").alias("month"), F.to_date(F.date_trunc("week", "date")).alias("week_start"),
        F.date_format("date", "EEEE").alias("weekday"), F.dayofweek("date").isin(1, 7).alias("is_weekend"))

    # ---- dashboard tables
    # A reschedule is the same call moved, so it is not counted as a new booking. Cancellations are counted and shown.
    paid = g["fact_booking"].filter("is_campaign and not is_reschedule")
    days = paid.groupBy(F.col("booking_date").alias("date"), "channel").agg(
        F.count("*").alias("bookings"), F.sum(F.col("is_canceled").cast("int")).alias("canceled"))
    leads = g["dim_lead"].filter("created_date is not null").groupBy(F.col("created_date").alias("date"), "channel").agg(F.count("*").alias("leads"))
    views = g["fact_media_engagement"].groupBy(F.col("view_date").alias("date"), "channel").agg(
        F.count("*").alias("video_sessions"), F.countDistinct("visitor_key").alias("video_viewers"))
    spend = s["marketing_spend"].withColumnRenamed("spend_date", "date")
    zero = ["bookings", "canceled", "leads", "video_sessions", "video_viewers"]
    # Spend files reach back before the webhook existed, and today's bookings have no spend yet. Cost per booking
    # is only fair on days that have both, so those days are flagged.
    # The first event of any kind shows when the webhook went live. The booking date cannot show it, because a booking made
    # weeks earlier arrives when it is canceled. A paid channel with no bookings since then has spend and zero bookings,
    # and its cost per booking is shown as "n/a".
    limits = s["calendly_booking"].agg(F.to_date(F.min(local("first_event_at"))).alias("lo")).crossJoin(spend.agg(F.max("date").alias("hi")))
    g["mart_channel_daily"] = spend.join(days, ["date", "channel"], "full").join(leads, ["date", "channel"], "full") \
        .join(views, ["date", "channel"], "full").fillna(0, zero).crossJoin(F.broadcast(limits)).withColumn(
        "in_cpb_window", F.coalesce(F.col("date").between(F.col("lo"), F.col("hi")), F.lit(False))) \
        .select("date", "channel", "spend", "in_cpb_window", *zero)

    weeks = g["fact_meeting"].filter("not is_canceled")
    g["mart_meeting_load_weekly"] = weeks.groupBy("employee_id", "week_start").agg(F.count("*").alias("meetings")) \
        .join(g["dim_employee"], "employee_id").select("employee_id", "employee_name", "week_start", "meetings")

    # One row per person (matched on email), across all three systems.
    watched = s["wistia_engagement"].filter("email is not null").groupBy("email").agg(
        F.min("received_at").alias("first_watched_at"), F.max("percent_viewed").alias("best_percent_viewed"),
        F.count("*").alias("video_sessions"))
    created = lead.filter("email is not null").groupBy("email").agg(
        F.min("created_at").alias("lead_created_at"), F.min_by("lead_id", "created_at").alias("lead_id"),
        F.min_by("lead_owner", "created_at").alias("lead_owner"))
    booked = b.filter("email is not null and not is_reschedule").groupBy("email").agg(
        F.min("booked_at").alias("first_booked_at"), F.count("*").alias("bookings"),
        F.min("is_canceled").alias("all_canceled"))
    j = watched.join(created, "email", "full").join(booked, "email", "full")
    # channel: the booking's campaign says most, then the CRM funnel, then the video link
    ch = g["fact_booking"].select("person_key", "channel", F.col("booked_at").alias("at"), F.lit(1).alias("rank")) \
        .unionByName(g["dim_lead"].select("person_key", "channel", F.col("created_at").alias("at"), F.lit(2).alias("rank"))) \
        .unionByName(g["fact_media_engagement"].select("person_key", "channel", F.col("received_at").alias("at"), F.lit(3).alias("rank"))) \
        .filter(F.col("person_key").isNotNull() & (F.col("channel") != OTHER))
    ch = latest(ch, ["person_key"], "rank", "at").select("person_key", "channel")
    g["mart_lead_journey"] = j.withColumn("person_key", F.sha2("email", 256)).join(ch, "person_key", "left").select(
        "person_key", mask_email("email").alias("email_masked"), F.coalesce("channel", F.lit(OTHER)).alias("channel"),
        "lead_id", "lead_owner", "first_watched_at", "best_percent_viewed", F.coalesce("video_sessions", F.lit(0)).alias("video_sessions"),
        "lead_created_at", "first_booked_at", F.coalesce("bookings", F.lit(0)).alias("bookings"),
        F.coalesce("all_canceled", F.lit(False)).alias("all_canceled"),
        F.round((F.col("first_booked_at").cast("long") - F.col("lead_created_at").cast("long")) / 3600, 2).alias("hours_lead_to_booking"))

    # How many people each system shares with another one. Viewers without an e-mail count as people, never as a match.
    ids = s["wistia_visitor"].select(F.lit("wistia").alias("source"), F.col("visitor_key").alias("person"), "email") \
        .unionByName(lead.select(F.lit("close").alias("source"), F.col("lead_id").alias("person"), "email")) \
        .unionByName(b.select(F.lit("calendly").alias("source"), F.coalesce("email", "booking_id").alias("person"), "email").distinct())
    shared = ids.filter("email is not null").groupBy("email").agg((F.countDistinct("source") > 1).alias("in_others"))
    g["mart_match_rate"] = ids.join(shared, "email", "left").groupBy("source").agg(
        F.count("*").alias("people"), F.count("email").alias("with_email"),
        F.sum(F.coalesce("in_others", F.lit(False)).cast("int")).alias("matched")) \
        .withColumn("pct_matched", F.round(100 * F.col("matched") / F.col("people"), 1))
    return g
