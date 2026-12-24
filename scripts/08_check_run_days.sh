#!/bin/bash
# STEP 8 - Evidence for the 3 consecutive days: every run of the daily schedule, and the current streak.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
aws stepfunctions list-executions --state-machine-arn $SM_ARN --max-results 100 --output json | python3 -c "
import collections, datetime, json, sys
from zoneinfo import ZoneInfo
days = collections.defaultdict(list)
for e in json.load(sys.stdin)['executions']:
    days[datetime.datetime.fromisoformat(e['startDate']).astimezone(ZoneInfo('America/New_York')).date()].append(e['status'])
for d in sorted(days): print(d, ', '.join(days[d]))
good = sorted((d for d in days if 'SUCCEEDED' in days[d]), reverse=True)
n = 0
while n < len(good) and (good[0] - good[n]).days == n: n += 1
print(f'== {n} day(s) in a row up to {good[0] if good else None}:', 'requirement met' if n >= 3 else f'{3 - n} to go')"
for q in Close Calendly Lead; do
  echo "== $q dead-letter queue: $(aws sqs get-queue-attributes --queue-url "$(out ${q}DeadLetters)" --attribute-names ApproximateNumberOfMessages --query Attributes.ApproximateNumberOfMessages --output text) waiting"
done
