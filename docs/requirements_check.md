# Requirements check against the brief

Where DEA's current requirements (design review tool, version 7) differ from the brief, they win.

Checked on 27 December 2026. **Built** = code and tests exist. **Live** = also seen working on AWS with real data.

| Brief | Status | Where |
|---|---|---|
| AWS/Azure only, no dbt, no Snowflake | Built | `infra/cloudformation.yaml` |
| Architecture and data model presented to SMEs, approved before implementation | **Done** | Approved by Bansari Modi on 24 December 2026; `solution_design.md` §10 |
| Redshift or Synapse warehouse | **Live** | Redshift Serverless; `sql/schema/`, `silver_to_gold.py` |
| 3 consecutive days (the brief said 7) | **Done** | 25, 26 and 27 December 2026, 6 runs, all succeeded; `scripts/08_check_run_days.sh` and the Pipeline health page |
| One real recovery during the run | **Done** | 26 December 2026; timeline in `recovery_test.md` |
| Reliable ingestion, idempotent, fault tolerant | Built | `solution_design.md` §3; tests for retries, repeats, late, failed and invalid messages |
| **CRM:** POST API; URL to SMEs | **Live** | `/crm`; DEA's Close webhook has sent leads since 25 December |
| CRM: file `crm_event_{lead_id}.json` in the source folder | **Live** | `webhook_receiver.py` |
| CRM: 10-minute delay | **Live** | SQS delay queue, `LeadDelaySeconds` = 600 |
| CRM: owner lookup, merge on lead_id, target folder | **Live** | `lead_enricher.py` |
| CRM: alert with the 7 fields, Slack or e-mail | **Live** by e-mail | Slack is supported but not switched on |
| CRM: ownership updates | Built | Needs `lead.updated` in the Close subscription; ask the SMEs to include it |
| **Wistia:** metadata, engagement metrics, visitor data | **Live** | `wistia_ingest.py`. No viewer has left an e-mail address, so views cannot be matched to leads or bookings yet |
| Wistia: pagination, incremental | Built | 100 per page; one saved mark per video |
| Wistia: token-based Basic Auth | Changed | Bearer token, which DEA also accepts; see `solution_design.md` §9 |
| **Calendly:** POST API, filter on the 3 event types | **Live** | `/calendly`; `is_campaign` |
| Calendly: daily spend file | **Live** | `spend_ingest.py` |
| 1.1 Daily calls by source | **Live** | SQL 01; Overview, Bookings |
| 1.2 Cost per booking by channel | **Live** | SQL 02; Overview, Channel attribution. "n/a" while there are no bookings |
| 1.3 Bookings trend, cumulative | **Live** | SQL 03; Bookings |
| 1.4 Attribution leaderboard, heatmap, top sources | **Live** with a stand-in | SQL 04; heatmap is channel by week, because spend has no campaign |
| 1.5 Hour and weekday: heatmap, histogram, pie | **Live** | SQL 05; Booking times |
| 1.6 Meetings per employee per week | **Live** | SQL 06; Meeting load |
| Combined CRM + Wistia + Calendly report, with match rate | **Live** | SQL 08, 09, 11; Leads and journey |
| Streamlit dashboard | **Live** | `dashboard/app.py` |
| CI/CD with GitHub | CI passes on GitHub; deploy is **not switched on** | `.github/workflows/`; the deploy job skips itself until the AWS role is added |
| Files named and documented | Built | README, this folder |
| Short video or presentation | **Done** | Architecture review deck in `deliverables/`. The results walkthrough shows real people's names, so it is handed in directly and not kept in this public repo |
