#!/bin/bash
# STEP 5 - Run the daily pipeline now and wait. After this it runs by itself at 07:00 New York time.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
RUN=$(aws stepfunctions start-execution --state-machine-arn $SM_ARN --query executionArn --output text)
echo "started $RUN"
while true; do
  ST=$(aws stepfunctions describe-execution --execution-arn "$RUN" --query status --output text)
  [ "$ST" = RUNNING ] || break; printf .; sleep 15
done
echo; echo "== $ST"
[ "$ST" = SUCCEEDED ] || { aws stepfunctions describe-execution --execution-arn "$RUN" --query '[error,cause]' --output text; exit 1; }
