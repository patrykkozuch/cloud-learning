#!/usr/bin/env bash
# What a colleague clicked together in the AWS console, long before this team used Terraform.
# Click "Create hand-made resources" to run it. It only creates what is missing, so running it
# again is safe.
set -euo pipefail

if ! aws ssm get-parameter --name /legacy/db-host >/dev/null 2>&1; then
  aws ssm put-parameter --name /legacy/db-host --type String --value db.internal:5432 \
    --description "Primary database endpoint" --tags Key=team,Value=data >/dev/null
  echo "Created the parameter /legacy/db-host"
fi

if [ -z "$(aws sns list-topics --query "Topics[?ends_with(TopicArn, ':legacy-alerts')].TopicArn" --output text)" ]; then
  topic_arn=$(aws sns create-topic --name legacy-alerts --attributes DisplayName="Legacy alerts" \
    --tags Key=team,Value=data --query TopicArn --output text)
  aws sns subscribe --topic-arn "$topic_arn" --protocol email \
    --notification-endpoint oncall@example.com >/dev/null
  echo "Created the topic legacy-alerts, with an email subscription for the on-call team"
fi

for name in reports exports; do
  bucket="cloudlearn-legacy-$name"
  if ! aws s3api head-bucket --bucket "$bucket" >/dev/null 2>&1; then
    aws s3api create-bucket --bucket "$bucket" >/dev/null
    aws s3api put-bucket-tagging --bucket "$bucket" --tagging 'TagSet=[{Key=team,Value=data}]'
    echo "Made by hand. Please don't delete." | aws s3 cp - "s3://$bucket/README.txt" >/dev/null
    echo "Created the bucket $bucket, with README.txt in it"
  fi
done

echo "The hand-made resources are ready."
