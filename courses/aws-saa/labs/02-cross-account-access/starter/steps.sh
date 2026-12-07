#!/usr/bin/env bash
# Complete the TODOs here and in the two JSON files, then click "Run steps.sh".
set -euo pipefail
BUCKET=saa-audit-reports
ROLE=saa-audit-reader
EXTERNAL_ID=audit-7731
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

# 1. The bucket and a report to share (done for you)
aws s3 mb "s3://$BUCKET" 2>/dev/null || echo "(bucket $BUCKET already exists)"
echo "Q3 revenue: 4.2M" > q3-report.txt
aws s3 cp q3-report.txt "s3://$BUCKET/2026/q3-report.txt"

# 2. The role the auditor will assume; its trust policy is trust-policy.json.
#    TODO: in trust-policy.json, add a Condition that requires the external ID.
#    TODO: limit sessions to one hour (the value is in seconds).
MAX_SESSION=43200
if aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  # Running again: delete the old role (its inline policies first) and start fresh.
  for policy in $(aws iam list-role-policies --role-name "$ROLE" --query PolicyNames --output text); do
    aws iam delete-role-policy --role-name "$ROLE" --policy-name "$policy"
  done
  aws iam delete-role --role-name "$ROLE"
fi
aws iam create-role --role-name "$ROLE" --assume-role-policy-document file://trust-policy.json \
  --max-session-duration "$MAX_SESSION" --query Role.Arn --output text

# 3. What the role may do once assumed: read-reports.json.
#    TODO: in read-reports.json, allow s3:GetObject on the objects in the bucket.
aws iam put-role-policy --role-name "$ROLE" --policy-name read-reports \
  --policy-document file://read-reports.json

# 4. Play the auditor: assume the role and look around with its temporary credentials.
#    TODO: pass the external ID to assume-role.
aws sts assume-role --role-arn "arn:aws:iam::$ACCOUNT:role/$ROLE" \
  --role-session-name auditor --duration-seconds 3600 > session.json
export AWS_ACCESS_KEY_ID=$(jq -r .Credentials.AccessKeyId session.json)
export AWS_SECRET_ACCESS_KEY=$(jq -r .Credentials.SecretAccessKey session.json)
export AWS_SESSION_TOKEN=$(jq -r .Credentials.SessionToken session.json)
aws sts get-caller-identity | tee whoami.json
aws s3 ls "s3://$BUCKET" --recursive
