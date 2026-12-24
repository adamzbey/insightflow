-- Gold star schema in Redshift Serverless. Run by scripts/create_tables.sh, by hand or from GitHub Actions; safe to repeat.
-- COPY fills columns by position, so the column order must match the PySpark tables (tests/test_warehouse.py checks it).
-- Primary keys are not enforced by Redshift; the PySpark jobs make sure they are unique, and the keys help the planner.
-- To change a table: DROP it here once, then run this file and the daily pipeline again. Everything is rebuilt from raw.
CREATE SCHEMA IF NOT EXISTS gold;

CREATE TABLE IF NOT EXISTS gold.dim_channel (
  channel varchar(max),
  channel_name varchar(max),
  is_paid boolean,
  PRIMARY KEY (channel)
);

CREATE TABLE IF NOT EXISTS gold.dim_date (
  date date,
  year integer,
  month integer,
  week_start date,
  weekday varchar(max),
  is_weekend boolean,
  PRIMARY KEY (date)
);

CREATE TABLE IF NOT EXISTS gold.dim_employee (
  employee_id varchar(max),
  employee_name varchar(max),
  PRIMARY KEY (employee_id)
);

CREATE TABLE IF NOT EXISTS gold.dim_lead (
  lead_id varchar(max),
  person_key varchar(max),
  display_name varchar(max),
  email_masked varchar(max),
  lead_owner varchar(max),
  funnel varchar(max),
  status_label varchar(max),
  created_at timestamp,
  created_date date,
  channel varchar(max),
  PRIMARY KEY (lead_id)
);

CREATE TABLE IF NOT EXISTS gold.dim_media (
  media_id varchar(max),
  name varchar(max),
  channel varchar(max),
  duration double precision,
  created_at timestamp,
  load_count bigint,
  play_count bigint,
  play_rate double precision,
  hours_watched double precision,
  engagement double precision,
  visitors bigint,
  snapshot_date varchar(max),
  PRIMARY KEY (media_id)
);

CREATE TABLE IF NOT EXISTS gold.fact_ad_spend (
  spend_date date,
  channel varchar(max),
  spend decimal(12,2),
  PRIMARY KEY (spend_date, channel)
);

CREATE TABLE IF NOT EXISTS gold.fact_booking (
  booking_id varchar(max),
  meeting_id varchar(max),
  person_key varchar(max),
  booking_date date,
  booking_ts_local timestamp,
  booking_hour integer,
  booking_weekday varchar(max),
  channel varchar(max),
  is_campaign boolean,
  utm_source varchar(max),
  utm_medium varchar(max),
  utm_campaign varchar(max),
  event_name varchar(max),
  booked_at timestamp,
  meeting_start timestamp,
  is_canceled boolean,
  is_reschedule boolean,
  PRIMARY KEY (booking_id)
);

CREATE TABLE IF NOT EXISTS gold.fact_lead_owner_change (
  lead_id varchar(max),
  event_id varchar(max),
  event_at timestamp,
  previous_owner varchar(max),
  new_owner varchar(max),
  PRIMARY KEY (event_id)
);

CREATE TABLE IF NOT EXISTS gold.fact_media_daily (
  media_id varchar(max),
  stat_date date,
  load_count bigint,
  play_count bigint,
  hours_watched double precision,
  PRIMARY KEY (media_id, stat_date)
);

CREATE TABLE IF NOT EXISTS gold.fact_media_engagement (
  event_key varchar(max),
  visitor_key varchar(max),
  media_id varchar(max),
  person_key varchar(max),
  view_date date,
  received_at timestamp,
  percent_viewed double precision,
  country varchar(max),
  channel varchar(max),
  utm_campaign varchar(max),
  PRIMARY KEY (event_key)
);

CREATE TABLE IF NOT EXISTS gold.fact_meeting (
  meeting_id varchar(max),
  employee_id varchar(max),
  meeting_start timestamp,
  meeting_date date,
  week_start date,
  is_canceled boolean,
  PRIMARY KEY (meeting_id, employee_id)
);

CREATE TABLE IF NOT EXISTS gold.mart_channel_daily (
  date date,
  channel varchar(max),
  spend decimal(12,2),
  in_cpb_window boolean,
  bookings bigint,
  canceled bigint,
  leads bigint,
  video_sessions bigint,
  video_viewers bigint,
  PRIMARY KEY (date, channel)
);

CREATE TABLE IF NOT EXISTS gold.mart_lead_journey (
  person_key varchar(max),
  email_masked varchar(max),
  channel varchar(max),
  lead_id varchar(max),
  lead_owner varchar(max),
  first_watched_at timestamp,
  best_percent_viewed double precision,
  video_sessions bigint,
  lead_created_at timestamp,
  first_booked_at timestamp,
  bookings bigint,
  all_canceled boolean,
  hours_lead_to_booking double precision,
  PRIMARY KEY (person_key)
);

CREATE TABLE IF NOT EXISTS gold.mart_match_rate (
  source varchar(max),
  people bigint,
  with_email bigint,
  matched bigint,
  pct_matched double precision,
  PRIMARY KEY (source)
);

CREATE TABLE IF NOT EXISTS gold.mart_meeting_load_weekly (
  employee_id varchar(max),
  employee_name varchar(max),
  week_start date,
  meetings bigint,
  PRIMARY KEY (employee_id, week_start)
);

CREATE TABLE IF NOT EXISTS gold.ops_pipeline_run (
  run_id varchar(max),
  process_date varchar(max),
  finished_at varchar(max),
  leads bigint,
  bookings bigint,
  video_events bigint,
  spend_rows bigint,
  quarantined bigint,
  newest_spend_date varchar(max),
  PRIMARY KEY (run_id)
);

-- Only AWS identities that may ask for database credentials can connect. They can read gold and nothing else.
GRANT USAGE ON SCHEMA gold TO PUBLIC;
GRANT SELECT ON ALL TABLES IN SCHEMA gold TO PUBLIC;
