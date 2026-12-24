# InsightFlow: text for the design review tool

Copy the section that fits each question. Attach `docs/images/architecture.png` and `docs/images/data_model.png`.

## Links
- Repository: https://github.com/adamzbey/insightflow
- Review deck (PDF): https://github.com/adamzbey/insightflow/blob/main/docs/deliverables/InsightFlow_Architecture_and_Data_Model_Review.pdf
- Full design: https://github.com/adamzbey/insightflow/blob/main/docs/solution_design.md

## Problem and goal
Marketing and sales data sits in three separate tools: Wistia (video views), Calendly (booked calls) and Close (CRM leads). InsightFlow brings them together with daily ad spend in one AWS warehouse. It shows what each channel's spend turns into, and it alerts the sales team about every new lead with the lead's owner already filled in.

## Architecture in short
There are two paths, both on AWS. No dbt, no Snowflake.

Real time: Close and Calendly call an API Gateway endpoint. A Lambda checks the signature and saves the raw event to S3. For a new lead it also saves crm_event_{lead_id}.json in the source folder. That file sends a message to an SQS queue that waits 10 minutes, so the CRM can assign an owner. A second Lambda looks up the owner file in the public S3 bucket, merges it on lead_id, saves the result in the target folder, and sends the New Lead Alert to Slack or e-mail.

Daily batch at 07:30 New York time: Step Functions runs two Lambdas side by side (Wistia Stats API and the ad spend files). Then one Glue job builds silver (clean, check, remove repeats) and a second builds gold (star schema and dashboard tables). Athena serves gold to a Streamlit dashboard on ECS.

## Data sources and ingestion
- Close CRM: webhook, real time, events lead.created and lead.updated.
- Calendly: webhook, real time, events invitee.created and invitee.canceled. The three campaign event types from the brief are filtered in the batch; the raw layer keeps everything.
- Wistia: REST API, daily, for media 8hunphufxp and 9k4tbcdfg0. Reads all pages (100 per page), one day at a time, and saves how far it got. Each run re-reads the last 2 days to catch late events.
- Ad spend: public S3 files, daily. Reads file_index.json and copies only new files.

## Storage layers
- Raw / source: JSON as received, never changed.
- Target: each lead merged with its owner.
- Silver: typed Parquet, one row per lead version, booking, meeting host, video session, and spend day.
- Gold: star schema and dashboard tables, registered in the Glue Data Catalog.

## Data model
- Dimensions: dim_lead, dim_media, dim_employee, dim_channel, dim_date.
- Facts: fact_booking (one row per Calendly invitee), fact_meeting (meeting and host), fact_ad_spend (day and channel), fact_media_engagement (viewing session), fact_media_daily (video and day), fact_lead_owner_change (owner change).
- Dashboard tables: mart_channel_daily, mart_meeting_load_weekly, mart_lead_journey, ops_pipeline_run.
- The three systems are joined on e-mail address, as in the brief's model. Gold stores a hash and a masked address, never the full e-mail.
- dim_lead holds the latest values (SCD type 1). fact_lead_owner_change keeps the owner history.

## Reliability, idempotency and recovery
- Repeated webhooks overwrite the same S3 object, because the key comes from the event id.
- If AWS is briefly unavailable, Close and Calendly retry the delivery.
- DynamoDB makes sure each alert is sent once, even when a message is processed twice.
- If there is no owner after 10 minutes, the lookup is tried three more times. Then the alert goes out as "Not assigned yet", so no lead is lost.
- Messages that fail 8 times go to a dead-letter queue and raise an alarm.
- Silver and gold are rebuilt from raw on every run, so running a day again never double-counts.
- New tables are published only after the whole run succeeded. Until then the dashboard shows the previous run.
- Each step retries on its own.

## Data quality
Rows with missing keys, unreadable dates, unknown channels, negative spend or impossible percentages go to a quarantine table with a reason. If more than 5% of rows are bad, the run stops and nothing is published.

## Metrics
- Daily calls booked by source: bookings per channel per day. A rescheduled call counts once.
- Cost per booking: spend / booked calls per channel, only for days that have both.
- Bookings trend: daily, weekly and cumulative.
- Channel attribution: leaderboard of bookings, spend and cost per booking, plus bookings per UTM campaign.
- Booking times: hour by weekday, New York time.
- Meeting load: total meetings / number of weeks, per employee.
- Lead journey: video watched, then lead created, then call booked, per person.

## Monitoring
E-mail when a run fails. Alarms when no run succeeded for 27 hours, when a lead ends in the dead-letter queue, when the receiver has errors, and when webhooks are refused. A Pipeline health page shows the count of consecutive days for the 7-day requirement.

## Security
Webhook signatures are checked (HMAC-SHA256). Tokens and keys are kept in Secrets Manager. S3 is private and encrypted, and accepts only TLS. Each service has its own limited role. The dashboard needs a password.

## Why these services
- API Gateway and Lambda: webhooks are rare and come in bursts, so pay per call.
- SQS delay queue: gives the 10-minute wait, retries and the dead-letter queue in one service.
- Glue with PySpark: serverless, and replaces dbt. The same code is tested on a laptop.
- Athena instead of Redshift: no idle cost at this data size. Redshift Serverless is the next step if queries grow.
- Step Functions instead of Airflow (MWAA): no monthly base cost, and its run history proves the 7 days.

## CI/CD
GitHub Actions runs tests, code checks and a template check on every push. Deployment uses OIDC, so no AWS keys are stored in GitHub, and it stays off until the design is approved.

## Trade-offs and open points
- Ad spend is given per channel, so cost per booking is shown by channel and week, not per UTM campaign.
- The brief asks for Basic Auth on Wistia. The current Wistia documentation lists Bearer tokens, so the design uses those. This has not been tried with the live API yet.
- Webhooks do not deliver the past, so bookings and leads start on the day the webhooks are created.
- The GitHub deploy role has administrator rights, limited to the main branch of this one repository. That is acceptable for a course account and should be narrowed for production.

## Status
Draft code is written and passes its automated tests on simulated data. Nothing is deployed. The 7-day run starts after approval.
