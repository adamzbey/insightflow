#!/bin/bash
# STEP 7 - Build the Streamlit image, push it to ECR and turn the dashboard on (about 6 minutes). Needs Docker (CloudShell has it).
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
aws secretsmanager get-secret-value --secret-id "$SECRET" --query SecretString --output text \
  | python3 -c "import json,sys; sys.exit(0 if json.load(sys.stdin).get('dashboard_password') else 'Set a dashboard password first: bash 01_setup.sh')"
REPO=${PROJECT}-dashboard; REG=${ACCOUNT}.dkr.ecr.${AWS_REGION}.amazonaws.com; TAG=${IMAGE_TAG:-$(date +%Y%m%d%H%M%S)}
aws ecr describe-repositories --repository-names $REPO >/dev/null 2>&1 || \
  aws ecr create-repository --repository-name $REPO --image-scanning-configuration scanOnPush=true >/dev/null
aws ecr get-login-password | docker login --username AWS --password-stdin $REG
docker build --platform linux/amd64 -t $REG/$REPO:$TAG ../dashboard
docker push $REG/$REPO:$TAG
aws cloudformation deploy --stack-name $STACK --template-file ../infra/cloudformation.yaml --capabilities CAPABILITY_IAM \
  --no-fail-on-empty-changeset --parameter-overrides DashboardImageUri=$REG/$REPO:$TAG
echo "== dashboard: $(out DashboardUrl)"
