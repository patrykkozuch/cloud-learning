"""Checks for the S3 data protection lab.

Usage: check.py rotation|versioning|encryption|private|tls|lock|lifecycle
"""

import json
import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

BUCKET = "saa-patient-records"
ALIAS = "alias/saa-records"

s3 = aws("s3")
kms = aws("kms")


def as_list(value):
    return value if isinstance(value, list) else [value]


def records_key():
    """The key behind alias/saa-records, as (key id, key ARN)."""
    for alias in kms.list_aliases().get("Aliases", []):
        if alias["AliasName"] == ALIAS and alias.get("TargetKeyId"):
            meta = kms.describe_key(KeyId=alias["TargetKeyId"])["KeyMetadata"]
            return meta["KeyId"], meta["Arn"]
    fail(f"The KMS alias {ALIAS} does not exist. Did you run Apply?")


def bucket_call(method, missing, **kwargs):
    try:
        return getattr(s3, method)(Bucket=BUCKET, **kwargs)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchBucket", "404"):
            fail(f"Bucket {BUCKET} does not exist. Did you run Apply?")
        fail(f"{missing} ({code})")


step = sys.argv[1]

if step == "rotation":
    key_id, _ = records_key()
    enabled = kms.get_key_rotation_status(KeyId=key_id).get("KeyRotationEnabled")
    expect(enabled, "Automatic rotation is off for the records key.")
    print("The records key rotates automatically")

elif step == "versioning":
    status = bucket_call("get_bucket_versioning", "Cannot read versioning").get("Status")
    expect(status == "Enabled", f"Versioning is {status or 'not configured'}; expected Enabled.")
    print("Versioning is enabled")

elif step == "encryption":
    key_id, key_arn = records_key()
    rules = bucket_call("get_bucket_encryption", "Default encryption is not configured")[
        "ServerSideEncryptionConfiguration"]["Rules"]
    rule = rules[0]
    default = rule.get("ApplyServerSideEncryptionByDefault", {})
    expect(default.get("SSEAlgorithm") == "aws:kms",
           f"Default encryption is {default.get('SSEAlgorithm')}; expected aws:kms (SSE-KMS).")
    configured = default.get("KMSMasterKeyID", "")
    expect(configured, "No KMS key is set, so S3 would use the AWS managed key aws/s3. Set kms_master_key_id.")
    expect(configured in (key_id, key_arn, ALIAS) or configured.endswith(key_id),
           f"Default encryption uses {configured}, not the records key.")
    expect(rule.get("BucketKeyEnabled"), "S3 Bucket Keys are off; every object would need its own KMS request.")
    print("SSE-KMS with the records key and a bucket key")

elif step == "private":
    pab = bucket_call("get_public_access_block", "Block Public Access is not configured")["PublicAccessBlockConfiguration"]
    off = [name for name, value in pab.items() if not value]
    expect(not off, f"These Block Public Access settings are off: {', '.join(off)}.")
    rules = bucket_call("get_bucket_ownership_controls", "Object Ownership is not configured")["OwnershipControls"]["Rules"]
    expect(rules and rules[0].get("ObjectOwnership") == "BucketOwnerEnforced",
           "Object Ownership should be BucketOwnerEnforced, which disables ACLs.")
    print("Public access is blocked and ACLs are disabled")

elif step == "tls":
    policy = json.loads(bucket_call("get_bucket_policy", "The bucket has no policy")["Policy"])
    bucket_arn = f"arn:aws:s3:::{BUCKET}"
    covered = set()
    for st in as_list(policy.get("Statement", [])):
        if st.get("Effect") != "Deny":
            continue
        condition = st.get("Condition", {}).get("Bool", {})
        values = [str(v).lower() for v in as_list(condition.get("aws:SecureTransport", []))]
        if values != ["false"]:
            continue
        principal = st.get("Principal")
        expect(principal == "*" or principal == {"AWS": "*"} or principal == {"AWS": ["*"]},
               "The TLS statement must apply to every principal (\"*\"), or someone could still connect without TLS.")
        actions = [a.lower() for a in as_list(st.get("Action", []))]
        expect("s3:*" in actions or "*" in actions, f"The TLS statement only denies {actions}; deny s3:* so no request slips through.")
        covered.update(as_list(st.get("Resource", [])))
    expect(covered, "No Deny statement tests aws:SecureTransport = false (condition test \"Bool\").")
    expect(bucket_arn in covered, f"The TLS rule does not cover the bucket itself ({bucket_arn}), so ListBucket would work without TLS.")
    expect(f"{bucket_arn}/*" in covered, f"The TLS rule does not cover the objects ({bucket_arn}/*).")
    print("Requests without TLS are denied for the bucket and its objects")

elif step == "lock":
    config = bucket_call("get_object_lock_configuration", "Object Lock is not configured")["ObjectLockConfiguration"]
    expect(config.get("ObjectLockEnabled") == "Enabled", "Object Lock is not enabled on the bucket.")
    retention = config.get("Rule", {}).get("DefaultRetention", {})
    expect(retention, "There is no default retention, so new records are not locked.")
    expect(retention.get("Mode") == "GOVERNANCE",
           f"Retention mode is {retention.get('Mode')}. The compliance officer must be able to override, so use GOVERNANCE.")
    days = retention.get("Days") or (retention.get("Years", 0) * 365)
    expect(days == 30, f"Records are locked for {days} days; expected 30.")
    print("New records are locked for 30 days in governance mode")

elif step == "lifecycle":
    rules = bucket_call("get_bucket_lifecycle_configuration", "There is no lifecycle configuration")["Rules"]
    enabled = [r for r in rules if r.get("Status") == "Enabled"]
    expect(enabled, "No lifecycle rule is enabled.")
    transitions = [t for r in enabled for t in r.get("NoncurrentVersionTransitions", [])]
    expect(any(t.get("StorageClass") == "GLACIER" and t.get("NoncurrentDays") == 30 for t in transitions),
           f"Expected noncurrent versions to move to GLACIER after 30 days; found {transitions or 'no transitions'}.")
    expirations = [r.get("NoncurrentVersionExpiration", {}) for r in enabled]
    expect(any(e.get("NoncurrentDays") == 365 for e in expirations),
           "Expected noncurrent versions to expire after 365 days.")
    filters = [r.get("Filter", {}) for r in enabled]
    expect(any(not f.get("Prefix") and "Tag" not in f and "And" not in f for f in filters),
           "Apply the rule to the whole bucket (an empty filter), not just a prefix.")
    print("Old versions go to Glacier after 30 days and are deleted after 365 days")

else:
    fail(f"unknown check {step!r}")
