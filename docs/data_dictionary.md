# Data dictionary

## Lake layout

| Prefix | Content |
|---|---|
| `raw/crm_events/dt=…/{event_id}.json` | Every Close event as received |
| `source/crm/crm_event_{lead_id}.json` | Fields needed for a new lead; starts the 10-minute delay |
| `target/crm/{lead_id}.json` | Lead merged with owner, latest version |
| `target/crm_history/{lead_id}_{event_id}.json` | Every merged version; the batch reads this |
| `raw/calendly_events/dt=…/{event}_{invitee_id}.json` | Every Calendly event as received |
| `raw/rejected/{source}/{message_id}.json` | Webhook events that were not valid, with the reason |
| `raw/wistia_media/`, `raw/wistia_by_date/`, `raw/wistia_events/` | Video details and lifetime stats, stats per day, viewing sessions |
| `raw/spend/spend_data_YYYY-MM-DD.json` | Ad spend files, one row per line |
| `silver/<table>/run=…/`, `gold/<table>/run=…/` | Parquet tables; the last 7 runs are kept. Redshift is loaded from `gold/` |
| `ops/runs/`, `ops/watermarks/` | Run log; how far the Wistia events have been read |

## Gold tables

In Redshift these are in the schema `gold`; the column types are in `sql/schema/gold_tables.sql`.

| Table | One row per | Main columns |
|---|---|---|
| `dim_lead` | lead | `person_key` (SHA-256 of e-mail), `display_name`, `email_masked`, `lead_owner` (last known), `funnel`, `status_label`, `channel` (from funnel name), `created_at` |
| `dim_media` | video | `name`, `channel` (from title), `duration`, latest lifetime stats |
| `dim_employee` | Calendly host | `employee_name` |
| `dim_channel` | channel | `channel_name`, `is_paid` |
| `dim_date` | calendar day | `year`, `month`, `week_start` (Monday), `weekday`, `is_weekend` |
| `fact_meeting` | meeting and host | `employee_id`, `meeting_date`, `week_start`, `is_canceled` |
| `fact_booking` | Calendly invitee | `channel`, `is_campaign`, `utm_*`, `booking_date`, `booking_hour`, `booking_weekday` (New York time), `meeting_start`, `is_canceled`, `is_reschedule` |
| `fact_ad_spend` | day and channel | `spend` in USD; the newest file wins |
| `fact_media_engagement` | viewing session | `visitor_key`, `person_key`, `percent_viewed` (0 to 1), `channel` (from the page's `utm_source`, else the video) |
| `fact_media_daily` | video and day | `load_count`, `play_count`, `hours_watched` |
| `fact_lead_owner_change` | owner change | `previous_owner` (empty for the first), `new_owner`, `event_at` |
| `mart_channel_daily` | day and channel | `spend`, `bookings`, `canceled`, `leads`, `video_sessions`, `video_viewers`, `in_cpb_window` |
| `mart_meeting_load_weekly` | employee and week | `meetings` (not canceled, by meeting date) |
| `mart_lead_journey` | person known by e-mail | first view, best % watched, lead created, owner, first booking, `hours_lead_to_booking` |
| `mart_match_rate` | source (`wistia`, `close`, `calendly`) | `people`, `with_email`, `matched` (e-mail also found in another source), `pct_matched` |
| `ops_pipeline_run` | successful daily run | row counts, rows set aside, `newest_spend_date` |

Channel values: `facebook_paid_ads`, `youtube_paid_ads`, `tiktok_paid_ads`, `other`.

## Quality checks (silver)

| Source | A row is set aside when |
|---|---|
| Close | lead id is missing, or event time is missing or unreadable |
| Calendly | booking id, booking time, event type or meeting time is missing |
| Wistia | event key, media id or time is missing; `percent_viewed` is outside 0 to 1; a count is negative |
| Ad spend | date is missing, channel is unknown, spend is missing or negative |
