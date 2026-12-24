# Solution design

## 1. Goal
One place to see what ad spend turns into: video views, CRM leads and booked calls, plus an alert to the sales team
for each new lead that already names its owner.

## 2. Architecture
> 2026-12-24: DEA's current requirements (review tool, version 7) need a Redshift or Synapse warehouse, a 3-day run and no
> signature check. The diagram shows that design. The draft code does not match it yet: it still uses Athena and has no intake queue in front of the webhook Lambda.

![architecture](images/architecture.png)

**Real time.** Close and Calendly post to API Gateway. A Lambda checks the signature, stores the event in S3 and answers.
For a lead it also writes `source/crm/crm_event_{lead_id}.json`. That file sends a message to an SQS queue that holds it for
10 minutes, so the CRM has time to assign an owner. A second Lambda then reads the owner file, merges on `lead_id`, writes
`target/crm/{lead_id}.json` and alerts Slack and/or e-mail. The queue lets many leads run side by side.

**Daily batch, 07:30 New York time.** Step Functions pulls Wistia and ad spend, then runs two Glue jobs: raw to silver
(clean, check, remove repeats) and silver to gold (star schema and dashboard tables). Athena serves gold to Streamlit.
The brief says spend lands at 06:00 EST, which is 07:00 on New York clocks in summer; 07:30 is after both.

## 3. Reliable, idempotent, recoverable

| What can go wrong | What happens |
|---|---|
| A webhook is delivered twice | The S3 key comes from the event id, so it overwrites itself |
| S3 or Lambda is down when a webhook arrives | The caller gets an error and retries (Close up to 72 h, Calendly up to 24 h) |
| The owner is not assigned after 10 minutes | Three more tries, 6 minutes apart. Then the alert goes out as "Not assigned yet" |
| The same lead message is processed twice | DynamoDB lets only one worker claim each alert, so the team gets one |
| Slack is down | The claim is released and the message is retried; after 8 tries it goes to the dead-letter queue and raises an alarm |
| Owner updates arrive out of order | The current file only moves forward in time; every version is kept in history |
| The Wistia backfill is too long for one Lambda call | Progress is saved per day; Step Functions calls again until it is finished |
| The daily run never starts | An alarm fires when there was no successful run for 27 hours |
| The spend file is late | The run continues, the next one picks the file up, and the Pipeline health page warns after 2 days |
| A daily run fails | Each step retries. If it still fails, an e-mail goes out and yesterday's tables stay in place |
| Someone starts the run again | Silver and gold are rebuilt from raw every time, so nothing is double-counted |
| Bad rows | Set aside in `dq_quarantine` with a reason. Over 5% bad rows stops the run before anything is published |

## 4. Data model
![data model](images/data_model.png)

The raw layer follows the model in the brief: Wistia (media stats, visitors, engagements), Close (leads), Calendly
(events, marketing spend), joined on e-mail. Details are in the [data dictionary](data_dictionary.md).

**History.** `dim_lead` keeps the latest values (SCD type 1); `fact_lead_owner_change` keeps every owner change, and raw keeps every event.
Bookings and leads start on the day the webhooks are created: webhooks do not deliver the past.

**Growth.** Each run rebuilds silver and gold from raw, which is simple and cannot drift. If it ever becomes slow, the first
step is to compact the small webhook files by month; the tables stay the same.

## 5. Business rules worth agreeing on

| Rule | Why |
|---|---|
| Channel of a booking = its Calendly event type | These are the three ids in the brief. `utm_source` is used only when the event type is not one of them |
| A reschedule is not a new booking; a cancellation still counts as a booking and is shown | The ad already paid for that call once |
| Cost per booking uses only days that have both spend and bookings | Spend files reach back before the webhook existed. Counting those days would inflate the cost |
| Cost is shown per channel, not per UTM campaign | Spend is delivered per channel. Splitting it over campaigns would be a guess |
| Meeting load covers all Calendly meetings, not only campaigns | The aim is to spot overload, and all meetings count for that |
| Days and hours are New York time | Matches the spend files |
| Gold holds a hashed key and a masked address, never a full e-mail | The dashboard does not need it |

## 6. Why each service

| Service | Why this one |
|---|---|
| API Gateway (HTTP API) + Lambda | Webhooks are rare and bursty: pay per call, nothing to keep running |
| SQS delay queue | The delay the brief points to, plus retries and a dead-letter queue |
| S3 | Cheap storage every other service reads; raw events are kept for rebuilding |
| DynamoDB | A conditional write is the simplest safe "send once" lock |
| Glue (PySpark) | Serverless Spark; the same code runs on a laptop for testing. Replaces dbt, which the brief rules out |
| Athena + Glue Data Catalog | A serverless warehouse with no idle cost. Redshift Serverless is the step up if query volume grows |
| Step Functions + EventBridge Scheduler | Retries, a visual history as proof of 7 days, and a time zone aware schedule |
| ECS Express Mode + Streamlit | The brief asks for Streamlit; Express Mode gives it an HTTPS address |
| SNS, CloudWatch, Secrets Manager | E-mails, alarms, and no key in code |

## 7. Security
Signatures are checked on both webhooks (HMAC-SHA256) and the Close organization id must match. With no
signing key set, requests are refused unless `ALLOW_UNSIGNED=true` is chosen on purpose. Buckets are private and encrypted, each function has
its own role, and the dashboard has a password. A signature is accepted for 4 days, because a sender may retry an
event for up to 72 hours after an outage; a replayed event overwrites itself and cannot send a second alert. The Wistia token lives only in Secrets Manager. The lake holds personal
data (names, e-mails, phone numbers in raw Calendly events, IP addresses): `cleanup.sh` deletes all of it.

## 8. Cost (estimate, not measured)
Two short Glue runs a day with 2 workers cost roughly $0.10 to $0.20. Lambda, SQS, DynamoDB, Athena and S3 stay in cents.
The dashboard is the largest part: a small container and a load balancer, roughly $1 to $2 a day while it is on.

## 9. Differences from the brief

| Brief | This design |
|---|---|
| Wistia with "token-based Basic Auth" | Bearer token. Wistia's current documentation lists Bearer as the supported way |
| Visitor-level data | Built from the events of the two videos. The visitors endpoint covers the whole account and cannot be filtered by video |
| Heatmap of cost per booking by channel **and campaign** | By channel and week, plus bookings per campaign, because spend has no campaign |

## 10. SME approval
The brief requires formal approval before implementation. Nothing has been deployed.

| SME | Decision | Date | Comments |
|---|---|---|---|
| Ninad | | | |
| Azmat | | | |
| Kareem | | | |
| Avirup | | | |
