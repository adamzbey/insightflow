#!/bin/bash
# Put failed messages back on the queue they came from, after the cause is fixed. Repeats are harmless: nothing is stored
# or alerted twice.   bash replay_dead_letters.sh close|calendly|lead
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
case "${1:-}" in
  close) NAME=CloseDeadLetters;; calendly) NAME=CalendlyDeadLetters;; lead) NAME=LeadDeadLetters;;
  *) echo "usage: bash replay_dead_letters.sh close|calendly|lead"; exit 1;;
esac
URL=$(out $NAME)
get() { aws sqs get-queue-attributes --queue-url "$URL" --attribute-names "$1" --query "Attributes.$1" --output text; }
echo "== $(get ApproximateNumberOfMessages) message(s) waiting"
aws sqs start-message-move-task --source-arn "$(get QueueArn)" >/dev/null      # no destination = the original queue
echo "== replay started. Leads wait the 10 minutes again before the owner lookup."
