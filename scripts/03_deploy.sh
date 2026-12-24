#!/bin/bash
# STEP 3 - Deploy the stack (about 10 minutes), make the warehouse tables, and print the two webhook URLs for the SMEs.
# GitHub Actions runs this same script, with ALERT_EMAIL from a repository secret.
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
EMAIL=${ALERT_EMAIL:-}
[ -n "$EMAIL" ] || read -rp "E-mail for lead and pipeline alerts: " EMAIL
KEY=$(bash package.sh)
SECRET_ARN=$(aws secretsmanager describe-secret --secret-id "$SECRET" --query ARN --output text)
aws cloudformation deploy --stack-name $STACK --template-file ../infra/cloudformation.yaml \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
  --parameter-overrides ProjectName=$PROJECT ArtifactBucket=$ART LambdaKey=$KEY SecretArn=$SECRET_ARN AlertEmail=$EMAIL
bash create_tables.sh
echo
echo "== Send these to the SMEs (Avirup / Azmat / Ninad / Kareem):"
echo "   Close CRM : $(out CrmWebhookUrl)"
echo "   Calendly  : $(out CalendlyWebhookUrl)"
echo "== Confirm the TWO 'AWS Notification - Subscription Confirmation' e-mails sent to the alert address (first deploy only)."
