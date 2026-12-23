#!/bin/bash
# Removes EVERYTHING this project created, data included, so nothing keeps costing money.
set -uo pipefail
cd "$(dirname "$0")"; source config.sh
read -rp "Delete the whole $PROJECT build AND ITS DATA in $ACCOUNT/$AWS_REGION? Type yes: " ok; [ "$ok" = yes ] || exit 1
python3 - <<P
import boto3
for b in ["$LAKE", "$ART"]:
    try:
        bk = boto3.resource("s3").Bucket(b); bk.object_versions.delete(); print("emptied", b)
        if b == "$ART": bk.delete()
    except Exception as e: print("skip", b, e.__class__.__name__)
P
aws ecr delete-repository --repository-name ${PROJECT}-dashboard --force >/dev/null 2>&1 && echo "ecr repo gone"
aws cloudformation delete-stack --stack-name $STACK && echo "== deleting stack..."
aws cloudformation wait stack-delete-complete --stack-name $STACK && echo "stack gone"
aws secretsmanager delete-secret --secret-id "$SECRET" --force-delete-without-recovery >/dev/null 2>&1 && echo "keys gone"
ROLE=${PROJECT}-github-deploy
aws iam detach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AdministratorAccess 2>/dev/null
aws iam delete-role --role-name $ROLE 2>/dev/null && echo "github role gone"
for g in $(aws logs describe-log-groups --log-group-name-prefix /aws/lambda/$PROJECT --query "logGroups[].logGroupName" --output text); do aws logs delete-log-group --log-group-name $g; done
echo "== cleanup finished. Ask the SMEs to delete the two webhooks as well."
