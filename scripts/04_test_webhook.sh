#!/bin/bash
# STEP 4 - Send one test lead to the live API and follow it: S3 within seconds, alert in 10 minutes or more.
# This lead has no owner file, so the alert arrives after about 30 minutes and says "Not assigned yet".
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
export URL=$(out CrmWebhookUrl) LAKE
python3 - <<'P'
import datetime, json, os, time, urllib.request, boto3
cfg = json.load(open("../config/pipeline_config.json"))
now = datetime.datetime.now(datetime.timezone.utc).isoformat(); lead = f"lead_TEST{int(time.time())}"
raw = json.dumps({"event": {"id": "ev_" + lead, "date_created": now, "organization_id": cfg["close_organization_id"], "object_type": "lead", "lead_id": lead,
    "action": "created", "data": {"display_name": "Test Lead", "status_label": "Potential", "date_created": now, cfg["close_funnel_field"]: "TEST"}}}).encode()
h = {"Content-Type": "application/json"}
print("API answered", urllib.request.urlopen(urllib.request.Request(os.environ["URL"], raw, h)).status)
print(f"Afterwards remove the test lead, so it does not reach the dashboard:  bash remove_test_lead.sh {lead}")
k = f"source/crm/crm_event_{lead}.json"
boto3.client("s3").get_waiter("object_exists").wait(Bucket=os.environ["LAKE"], Key=k, WaiterConfig={"Delay": 3, "MaxAttempts": 20}); print("saved", k)
print(f"Follow the alert:  aws logs tail /aws/lambda/insightflow-lead-enricher --follow")
P
