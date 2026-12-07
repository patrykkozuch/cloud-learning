#!/usr/bin/env bash
# Complete each TODO, then click "Run steps.sh" (or run `bash steps.sh`).
# The AWS CLI already points at the local emulator: see `env | grep AWS_`.
set -euo pipefail
BUCKET=notes-bucket

# 1. Create the bucket (done for you)
aws s3 mb "s3://$BUCKET" || echo "(the bucket already exists)"

# 2. TODO: enable versioning on the bucket
# aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=...

# 3. Upload hello.txt, change it, upload it again
echo "first version" > hello.txt
aws s3 cp hello.txt "s3://$BUCKET/hello.txt"
# TODO: change hello.txt and upload it a second time

# 4. Show the versions S3 keeps
aws s3api list-object-versions --bucket "$BUCKET" --prefix hello.txt \
  --query 'Versions[].{Version: VersionId, Latest: IsLatest, Size: Size}' --output table
