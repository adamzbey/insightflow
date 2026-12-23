#!/bin/bash
# STEP 6 - Run every query in sql/athena/ and save the answers in results/*.csv
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
mkdir -p ../results
for f in ../sql/athena/*.sql; do
  n=$(basename "$f" .sql)
  q=$(aws athena start-query-execution --work-group $PROJECT --query-execution-context Database=${PROJECT}_gold --query-string "file://$f" --query QueryExecutionId --output text)
  while true; do
    s=$(aws athena get-query-execution --query-execution-id "$q" --query QueryExecution.Status.State --output text)
    case $s in SUCCEEDED) break;; FAILED|CANCELLED) echo "$n $s: $(aws athena get-query-execution --query-execution-id "$q" --query QueryExecution.Status.StateChangeReason --output text)"; exit 1;; esac
    sleep 1
  done
  aws s3 cp --only-show-errors "$(aws athena get-query-execution --query-execution-id "$q" --query QueryExecution.ResultConfiguration.OutputLocation --output text)" "../results/$n.csv"
  echo "ok $n ($(($(wc -l < "../results/$n.csv") - 1)) rows)"
done
