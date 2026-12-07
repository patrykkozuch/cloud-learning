"""Checks for the S3 CLI lab. Usage: check.py bucket|versioning|versions"""

import sys

from cloudlearn.checks import aws, expect

BUCKET = "notes-bucket"
s3 = aws("s3")
step = sys.argv[1]

names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
expect(BUCKET in names, f"Bucket {BUCKET!r} not found. Buckets: {', '.join(names) or 'none'}")

if step == "versioning":
    status = s3.get_bucket_versioning(Bucket=BUCKET).get("Status")
    expect(status == "Enabled", f"Versioning is {status or 'not configured'}; expected Enabled")
elif step == "versions":
    versions = s3.list_object_versions(Bucket=BUCKET, Prefix="hello.txt").get("Versions", [])
    versions = [v for v in versions if v["Key"] == "hello.txt" and v.get("VersionId") not in (None, "null")]
    expect(len(versions) >= 2, f"Found {len(versions)} version(s) of hello.txt made while versioning was on; expected at least 2")

print("OK")
