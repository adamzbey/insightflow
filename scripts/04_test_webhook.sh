#!/bin/bash
# STEP 4 - Send one signed test lead to the live API and follow it: S3 now, alert in 10 minutes or more.
# This lead has no owner file, so the alert arrives after about 30 minutes and says "Not assigned yet".
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
export URL=$(out CrmWebhookUrl) LAKE
python3 - <<'P'
import datetime, hashlib, hmac, json, os, time, urllib.request, boto3
cfg = json.load(open("../config/pipeline_config.json"))
key = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["SECRET"])["SecretString"])["close_signature_key"]
now = datetime.datetime.now(datetime.timezone.utc).isoformat(); lead = f"lead_TEST{int(time.time())}"
raw = json.dumps({"event": {"id": "ev_" + lead, "date_created": now, "organization_id": cfg["close_organization_id"], "object_type": "lead", "lead_id": lead,
    "action": "created", "data": {"display_name": "Test Lead", "status_label": "Potential", "date_created": now, cfg["close_funnel_field"]: "TEST"}}}).encode()
h = {"Content-Type": "application/json"}
if key:
    t = str(int(time.time())); h |= {"Close-Sig-Timestamp": t, "Close-Sig-Hash": hmac.new(bytes.fromhex(key), t.encode() + raw, hashlib.sha256).hexdigest()}
print("API answered", urllib.request.urlopen(urllib.request.Request(os.environ["URL"], raw, h)).status)
k = f"source/crm/crm_event_{lead}.json"
boto3.client("s3").head_object(Bucket=os.environ["LAKE"], Key=k); print("saved", k)
print(f"Follow the alert:  aws logs tail /aws/lambda/insightflow-lead-enricher --follow")
print(f"Afterwards remove the test lead, so it does not reach the dashboard:  bash remove_test_lead.sh {lead}")
P
