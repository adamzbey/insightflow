#!/bin/bash
# Remove one test lead made by 04_test_webhook.sh. Only accepts lead_TEST ids.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
[[ "${1:-}" =~ ^lead_TEST[0-9]+$ ]] || { echo "usage: bash remove_test_lead.sh lead_TEST1234567890"; exit 1; }
aws s3 rm "s3://$LAKE/" --recursive --exclude "*" --include "source/crm/crm_event_$1.json" --include "target/crm/$1.json" \
  --include "target/crm_history/$1_*" --include "raw/crm_events/*/ev_$1.json"
