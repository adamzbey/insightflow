#!/bin/bash
# STEP 9 - Let GitHub Actions deploy to this account (OIDC: no AWS keys stored in GitHub).
#   GITHUB_REPO=adamzbey/insightflow bash 09_github_cicd.sh
set -euo pipefail
cd "$(dirname "$0")"; source config.sh
REPO=${GITHUB_REPO:?set GITHUB_REPO=owner/name}
P=arn:aws:iam::$ACCOUNT:oidc-provider/token.actions.githubusercontent.com
aws iam get-open-id-connect-provider --open-id-connect-provider-arn $P >/dev/null 2>&1 || \
  aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com >/dev/null
# GitHub sends repo:owner/name:... or, in the newer format, repo:owner@ID/name@ID:... Trust exactly main of this repo in both.
read -rp "GitHub owner id and repo id (gh api repos/$REPO --jq '\"\(.owner.id) \(.id)\"'): " OWNER_ID REPO_ID
cat > /tmp/trust.json <<J
{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Federated":"$P"},"Action":"sts:AssumeRoleWithWebIdentity",
 "Condition":{"StringEquals":{"token.actions.githubusercontent.com:aud":"sts.amazonaws.com",
  "token.actions.githubusercontent.com:sub":["repo:$REPO:ref:refs/heads/main","repo:${REPO%%/*}@$OWNER_ID/${REPO##*/}@$REPO_ID:ref:refs/heads/main"]}}}]}
J
ROLE=${PROJECT}-github-deploy
aws iam create-role --role-name $ROLE --assume-role-policy-document file:///tmp/trust.json >/dev/null 2>&1 || \
  aws iam update-assume-role-policy --role-name $ROLE --policy-document file:///tmp/trust.json
# Demo shortcut: admin rights, but ONLY for pushes to main of this one repo. Tighten for production.
aws iam attach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
echo "== In GitHub: Settings > Secrets and variables > Actions"
echo "   secret   AWS_DEPLOY_ROLE_ARN = arn:aws:iam::$ACCOUNT:role/$ROLE"
echo "   secret   ALERT_EMAIL         = the address for lead and pipeline alerts"
echo "   variable AWS_REGION          = $AWS_REGION"
