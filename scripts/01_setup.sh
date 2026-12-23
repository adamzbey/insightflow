#!/bin/bash
# STEP 1 - Code bucket, and one secret holding every key. Nothing you type is shown, saved in history or committed.
# Run it again at any time to add or change a key: press Enter to keep what is already there.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh

echo "== code bucket $ART"
aws s3api head-bucket --bucket "$ART" 2>/dev/null || aws s3 mb "s3://$ART"
aws s3api put-public-access-block --bucket "$ART" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

echo "== keys (Enter = keep the current value, or leave empty)"
ask() { read -rsp "  $1: " REPLY; echo; export "$2=$REPLY"; }
ask "Wistia API token (from the project brief)" K_wistia_token
ask "Close webhook signature_key (from the SMEs, after they create the webhook)" K_close_signature_key
ask "Calendly webhook signing_key (from the SMEs)" K_calendly_signing_key
ask "Slack incoming webhook URL (optional; e-mail alerts work without it)" K_slack_webhook_url
ask "Dashboard password (your choice)" K_dashboard_password
python3 - <<'P'
import json, os, boto3
sm, name = boto3.client("secretsmanager"), os.environ["SECRET"]
keys = ["wistia_token", "close_signature_key", "calendly_signing_key", "slack_webhook_url", "dashboard_password"]
try:
    old = json.loads(sm.get_secret_value(SecretId=name)["SecretString"])
except sm.exceptions.ResourceNotFoundException:
    old = None
value = {k: os.environ.get("K_" + k, "").strip() or (old or {}).get(k, "") for k in keys}
if old is None:
    sm.create_secret(Name=name, SecretString=json.dumps(value))
else:
    sm.put_secret_value(SecretId=name, SecretString=json.dumps(value))
for k in keys:
    print(f"  {k:24}", "set" if value[k] else "empty")
P
echo "== done. Next: bash 02_check_wistia.sh"
