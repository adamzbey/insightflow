# Requirements check against the brief

Where DEA's current requirements (design review tool, version 7) differ from the brief, they win.

**Built** = code and tests exist, run locally on simulated data. **After deploy** = needs the live AWS stack. **Open** = not done.

| Brief | Status | Where |
|---|---|---|
| AWS/Azure only, no dbt, no Snowflake | Built | `infra/cloudformation.yaml` |
| Architecture and data model presented to SMEs, approved before implementation | **Done** | Approved by Bansari Modi on 24 December 2026; `solution_design.md` §10 |
| Redshift or Synapse warehouse | Built, **live check open** | Redshift Serverless; `sql/schema/`, `silver_to_gold.py`. The load is tested without a real Redshift |
| 3 consecutive days (the brief said 7) | **After deploy** | Daily schedule; proof with `scripts/08_check_run_days.sh`; rows per source per day on the Pipeline health page |
| One real recovery during the run | **After deploy** | `scripts/replay_dead_letters.sh`; steps in `deployment_day.md` |
| Reliable ingestion, idempotent, fault tolerant | Built | `solution_design.md` §3; tests for retries, repeats, late, failed and invalid messages |
| **CRM:** POST API; URL to SMEs | Built / **after deploy** | `/crm`; printed by `03_deploy.sh` |
| CRM: file `crm_event_{lead_id}.json` in the source folder | Built | `webhook_receiver.py` |
| CRM: 10-minute delay | Built | SQS delay queue, `LeadDelaySeconds` = 600 |
| CRM: owner lookup, merge on lead_id, target folder | Built | `lead_enricher.py` |
| CRM: alert with the 7 fields, Slack or e-mail | Built | Both supported |
| CRM: ownership updates | Built | Needs `lead.updated` in the Close subscription; ask the SMEs to include it |
| **Wistia:** metadata, engagement metrics, visitor data | Built, **live check open** | `wistia_ingest.py`. Not yet called with the real token; `02_check_wistia.sh` does that |
| Wistia: pagination, incremental | Built | 100 per page; one saved mark per video |
| Wistia: token-based Basic Auth | Changed | Bearer token, which DEA also accepts; see `solution_design.md` §9 |
| **Calendly:** POST API, filter on the 3 event types | Built | `/calendly`; `is_campaign` |
| Calendly: daily spend file | Built | `spend_ingest.py`; tested with the real public files |
| 1.1 Daily calls by source | Built | SQL 01; Overview, Bookings |
| 1.2 Cost per booking by channel | Built | SQL 02; Overview, Channel attribution. "n/a" while there are no bookings |
| 1.3 Bookings trend, cumulative | Built | SQL 03; Bookings |
| 1.4 Attribution leaderboard, heatmap, top sources | Built with a stand-in | SQL 04; heatmap is channel by week, because spend has no campaign |
| 1.5 Hour and weekday: heatmap, histogram, pie | Built | SQL 05; Booking times |
| 1.6 Meetings per employee per week | Built | SQL 06; Meeting load |
| Combined CRM + Wistia + Calendly report, with match rate | Built | SQL 08, 09, 11; Leads and journey |
| Streamlit dashboard | Built | `dashboard/app.py` |
| CI/CD with GitHub | CI passes on GitHub; deploy is **not switched on** | `.github/workflows/`; the deploy job skips itself until the AWS role is added |
| Files named and documented | Built | README, this folder |
| Short video or presentation | Partly (video is optional) | Architecture review deck is ready. A results walkthrough needs live screenshots |
