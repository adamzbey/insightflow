# InsightFlow: marketing and sales data in one place

Close CRM leads, Calendly bookings, Wistia video views and ad spend, joined into one AWS warehouse, with a
real-time alert to the sales team for every new lead and a Streamlit dashboard. Built for the Data Engineer Academy
"Project InsightFlow" brief. AWS only, no dbt, no Snowflake.

![architecture](docs/images/architecture.png)

**Status:** finished. The [architecture and data model](docs/deliverables/InsightFlow_Architecture_and_Data_Model_Review.pdf) were approved by
Bansari Modi (DEA) on 24 December 2026. The pipeline then ran on AWS with real data and succeeded 3 days in a row, 25 to 27 December. On 26 December
a real failure was caused on purpose and recovered without losing the lead ([timeline](docs/recovery_test.md)). DEA reviewed the results on
28 December, and the AWS resources were removed that day. The scripts below build everything again.

## What's in the repo

| Folder | What it is |
|---|---|
| `src/lambdas/` | Webhook receivers (Close, Calendly), lead enricher (owner lookup + alert), Wistia pull, ad-spend pull |
| `src/glue/` | PySpark: `if_transforms.py` holds **all business rules**; two thin Glue jobs call it |
| `orchestration/` | Step Functions workflow for the daily run |
| `infra/` | One CloudFormation template for the whole stack |
| `sql/schema/`, `sql/redshift/` | The Redshift tables, and the 11 metric queries |
| `dashboard/` | Streamlit app (8 pages) and its Dockerfile |
| `config/pipeline_config.json` | Media ids, campaign ids, channel rules, time zone, limits |
| `scripts/` | Numbered CloudShell scripts, from setup to cleanup |
| `local/` | Run everything on a laptop: simulator and local pipeline |
| `tests/` | pytest: Lambdas, business rules, warehouse load, and the whole path end to end |
| `.github/workflows/` | CI (tests, lint, template check, image build) and CD (deploy to AWS) |
| `docs/` | Solution design, data dictionary, requirements check, run guide, deployment-day checklist |

## Run it on a laptop (Python 3.11 to 3.13, Java 17 or 21)

```bash
pip install -r requirements-dev.txt
python local/simulate.py --live-spend        # invented leads, bookings and views through the real Lambda code; real spend files
python local/run_local.py                    # silver + gold tables -> local/output/
DATA_SOURCE=local streamlit run dashboard/app.py
pytest -q
```

## Deploy to AWS (CloudShell, us-east-1)

Follow [docs/run_guide.md](docs/run_guide.md). In short:

```bash
cd scripts
bash 01_setup.sh            # code bucket + one secret with the token and passwords (typed, never committed)
bash 02_check_wistia.sh     # one call per Wistia endpoint: are the token and field names right?
bash 03_deploy.sh           # the stack and warehouse tables; prints the two webhook URLs for the SMEs
bash 04_test_webhook.sh     # one test lead through the live API
bash 05_run_pipeline.sh     # first full run, then daily at 07:00 New York time
bash 06_query_metrics.sh    # every metric query -> results/*.csv
bash 07_deploy_dashboard.sh # Streamlit on ECS, prints the address
bash 08_check_run_days.sh   # evidence for the 3 consecutive days, and the dead-letter queues
bash cleanup.sh             # remove everything
```
