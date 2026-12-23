#!/bin/bash
# STEP 3 - Deploy the stack (about 5 minutes) and print the two webhook URLs for the SMEs.
#   ALLOW_UNSIGNED=true bash 03_deploy.sh    accept webhooks before the SMEs have sent the signing keys (see docs/run_guide.md)
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
EMAIL=${ALERT_EMAIL:-}
[ -n "$EMAIL" ] || read -rp "E-mail for lead and pipeline alerts: " EMAIL
KEY=$(bash package.sh)
SECRET_ARN=$(aws secretsmanager describe-secret --secret-id "$SECRET" --query ARN --output text)
aws cloudformation deploy --stack-name $STACK --template-file ../infra/cloudformation.yaml \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
  --parameter-overrides ProjectName=$PROJECT ArtifactBucket=$ART LambdaKey=$KEY SecretArn=$SECRET_ARN \
    AlertEmail=$EMAIL AllowUnsigned=${ALLOW_UNSIGNED:-false}
echo
echo "== Send these to the SMEs (Avirup / Azmat / Ninad / Kareem):"
echo "   Close CRM : $(out CrmWebhookUrl)"
echo "   Calendly  : $(out CalendlyWebhookUrl)"
echo "== Confirm the TWO 'AWS Notification - Subscription Confirmation' e-mails sent to $EMAIL."
