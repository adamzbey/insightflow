# Solution design

## 1. Goal
One place to see what ad spend turns into: video views, CRM leads and booked calls, plus an alert to the sales team
for each new lead that already names its owner.

## 2. Architecture
> Approved on 24 December 2026 (section 10). DEA's requirements in the design review tool (version 7) replace parts of the brief:
> a Redshift or Synapse warehouse, a 3-day run instead of 7, and no webhook signing keys.

![architecture](images/architecture.png)

**Real time.** Close and Calendly each have their own API Gateway route, SQS intake queue and receiver Lambda. API Gateway puts the
event on the queue before it answers, so an event is safe before any code runs. The receiver stores it in S3. For a lead it also
writes `source/crm/crm_event_{lead_id}.json`. That file sends a message to a second SQS queue that holds it for 10 minutes, so
the CRM has time to assign an owner. The enricher Lambda then reads the owner file, merges on `lead_id`, writes
`target/crm/{lead_id}.json` and alerts Slack and/or e-mail. The queue lets many leads run side by side.

**Daily batch, 07:00 New York time.** Step Functions pulls Wistia and ad spend, then runs two Glue jobs: raw to silver
(clean, check, remove repeats) and silver to gold (star schema and dashboard tables). The second job loads gold into
Redshift Serverless in one transaction, and Streamlit reads it from there.
The spend file for the day before lands at 10:00 UTC, which is 05:00 or 06:00 in New York; a late file is picked up by the next run.

## 3. Reliable, idempotent, recoverable

| What can go wrong | What happens |
|---|---|
| A webhook is delivered twice | The S3 key comes from the event id, so it overwrites itself |
| S3 or Lambda is down when a webhook arrives | The event is already on its queue. After 5 tries it waits up to 14 days in that source's dead-letter queue, an alarm e-mails us, and `replay_dead_letters.sh` puts it back |
| API Gateway or SQS is down | The caller gets an error and retries (Close up to 72 h, Calendly up to 24 h) |
| An event is not valid | It is kept in `raw/rejected/` with the reason. Retrying would not help |
| The owner is not assigned after 10 minutes | Three more tries, 6 minutes apart. Then the alert goes out as "Not assigned yet" |
| The same lead message is processed twice | DynamoDB lets only one worker claim each alert, so the team gets one |
| Slack is down | The claim is released and the message is retried; after 8 tries it goes to the dead-letter queue and raises an alarm |
| Owner updates arrive out of order | The current file only moves forward in time; every version is kept in history |
| The Wistia backfill is too long for one Lambda call | Progress is saved per day; Step Functions calls again until it is finished |
| The daily run never starts | An alarm fires when there was no successful run for 27 hours |
| The spend file is late | The run continues, the next one picks the file up, and the Pipeline health page warns after 2 days |
| A daily run fails | Each step retries. If it still fails, an e-mail goes out and yesterday's tables stay in place. All tables load into Redshift in one transaction, so the dashboard never shows half a load |
| Someone starts the run again | Silver and gold are rebuilt from raw every time, so nothing is double-counted |
| Bad rows | Set aside in `dq_quarantine` with a reason. Over 5% bad rows stops the run before anything is loaded |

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
| Until a day has both spend and bookings, cost per booking shows "n/a" and spend is still shown | Zero would read as free, and spend from before the webhook did not buy the new bookings |
| People are joined on e-mail, and the match rate is reported per source | Most video viewers are anonymous. The channel and day view counts everyone; the person view only those with an e-mail |
| Meeting load covers all Calendly meetings, not only campaigns | The aim is to spot overload, and all meetings count for that |
| Days and hours are New York time | Matches the spend files |
| Gold holds a hashed key and a masked address, never a full e-mail | The dashboard does not need it |

## 6. Why each service

| Service | Why this one |
|---|---|
| API Gateway (HTTP API) + Lambda | Webhooks are rare and bursty: pay per call, nothing to keep running |
| SQS intake queues | One per source, so a failure in one never blocks the other, and no event depends on our code being up |
| SQS delay queue | The delay the brief points to, plus retries and a dead-letter queue |
| S3 | Cheap storage every other service reads; raw events are kept for rebuilding |
| DynamoDB | A conditional write is the simplest safe "send once" lock |
| Glue (PySpark) | Serverless Spark; the same code runs on a laptop for testing. Replaces dbt, which the brief rules out |
| Redshift Serverless | The warehouse DEA requires. No compute charge while nobody queries it. Starts at 4 RPU, the smallest size |
| Step Functions + EventBridge Scheduler | Retries, a visual history as proof of the 3 days, and a time zone aware schedule |
| ECS Express Mode + Streamlit | The brief asks for Streamlit; Express Mode gives it an HTTPS address |
| SNS, CloudWatch, Secrets Manager | E-mails, alarms, and no key in code |

## 7. Security
DEA gives no webhook signing keys, so senders are not verified by signature. Anyone who learned a URL could send fake events, so the
URLs are shared only with the SMEs. Every event must have the expected shape, and a Close event the right organization id;
the rest is set aside in `raw/rejected/`. Buckets are private and encrypted, each function has its own role, the warehouse password is
generated by AWS, and the dashboard has a password. The Wistia token lives only in Secrets Manager. The lake holds personal
data (names, e-mails, phone numbers in raw Calendly events, IP addresses): `cleanup.sh` deletes all of it.

## 8. Cost (estimate, not measured)
Two short Glue runs a day with 2 workers cost roughly $0.10 to $0.20. Lambda, SQS, DynamoDB and S3 stay in cents.
Redshift at 4 RPU costs $1.50 per hour of use (us-east-1), counted per second with at least 60 seconds each time. A daily load and a few
dashboard visits should stay under $1 a day; a dashboard open all day costs more, so its results are cached for 15 minutes.
The dashboard container and load balancer add roughly $1 to $2 a day while they are on.

## 9. Differences from the brief

| Brief | This design |
|---|---|
| 7 consecutive days, approval by the named SMEs | 3 consecutive days and one approver, as DEA's current requirements say |
| Wistia with "token-based Basic Auth" | Bearer token. Wistia's current documentation lists Bearer as the supported way, and DEA accepts both |
| Visitor-level data | Built from the events of the two videos. The visitors endpoint covers the whole account and cannot be filtered by video |
| Heatmap of cost per booking by channel **and campaign** | By channel and week, plus bookings per campaign, because spend has no campaign |

## 10. SME approval

| SME | Decision | Date | Comments |
|---|---|---|---|
| Bansari Modi | Approved | 24 December 2026, in the DEA design review tool | Asked why Lambda rather than Glue Python Shell, and why Step Functions rather than Glue Workflow |

**Lambda, not Glue Python Shell.** The pulls are short API calls that last seconds to minutes. Lambda bills by the millisecond, and the webhooks need
it anyway, so there is one way to write and deploy small functions.

**Step Functions, not Glue Workflow.** The run mixes Lambdas and Glue jobs, and the Wistia backfill loops until it is done. A Glue
Workflow starts Glue jobs and crawlers only. EventBridge Scheduler also handles New York time, including daylight saving.
