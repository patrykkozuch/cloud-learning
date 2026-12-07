"""Checks for the S3 replication lab.

Usage: check.py region|versioning|trust|permissions|rule|deletes|rtc
"""

import fnmatch
import json
import sys
from urllib.parse import unquote

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

PRIMARY = "saa-orders-primary"
DR = "saa-orders-dr"
DR_REGION = "us-west-2"
ROLE = "saa-orders-replication"
PREFIX = "exports/"

s3 = aws("s3")
iam = aws("iam")


def as_list(value):
    return value if isinstance(value, list) else [value]


def as_document(value):
    """IAM returns policy documents as dicts or as URL-encoded JSON strings."""
    if isinstance(value, str):
        return json.loads(unquote(value))
    return value


def bucket_call(method, bucket, missing, **kwargs):
    try:
        return getattr(s3, method)(Bucket=bucket, **kwargs)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchBucket", "404"):
            fail(f"Bucket {bucket} does not exist. Run Apply and fix any errors it reports.")
        fail(f"{missing} ({code})")


def get_role():
    try:
        return iam.get_role(RoleName=ROLE)["Role"]
    except ClientError:
        fail(f"Role {ROLE} does not exist. Run Apply and fix any errors it reports.")


def role_statements():
    """Every Allow/Deny statement in the role's inline and attached policies."""
    statements = []
    for name in iam.list_role_policies(RoleName=ROLE).get("PolicyNames", []):
        document = as_document(iam.get_role_policy(RoleName=ROLE, PolicyName=name)["PolicyDocument"])
        statements += as_list(document.get("Statement", []))
    for attached in iam.list_attached_role_policies(RoleName=ROLE).get("AttachedPolicies", []):
        policy = iam.get_policy(PolicyArn=attached["PolicyArn"])["Policy"]
        version = iam.get_policy_version(PolicyArn=policy["Arn"], VersionId=policy["DefaultVersionId"])
        statements += as_list(as_document(version["PolicyVersion"]["Document"]).get("Statement", []))
    return statements


def matches(patterns, value, *, case_sensitive):
    for pattern in as_list(patterns):
        if case_sensitive and fnmatch.fnmatchcase(value, pattern):
            return True
        if not case_sensitive and fnmatch.fnmatchcase(value.lower(), pattern.lower()):
            return True
    return False


def allowed(statements, action, resource):
    """Simplified IAM evaluation: an explicit Deny wins, otherwise any Allow."""
    result = False
    for statement in statements:
        if "Condition" in statement:
            continue  # this lab does not need conditions
        if "Action" in statement:
            action_ok = matches(statement["Action"], action, case_sensitive=False)
        else:
            action_ok = not matches(statement.get("NotAction", []), action, case_sensitive=False)
        if "Resource" in statement:
            resource_ok = matches(statement["Resource"], resource, case_sensitive=True)
        else:
            resource_ok = not matches(statement.get("NotResource", []), resource, case_sensitive=True)
        if action_ok and resource_ok:
            if statement.get("Effect") == "Deny":
                return False
            result = True
    return result


def replication_rule():
    try:
        config = s3.get_bucket_replication(Bucket=PRIMARY)["ReplicationConfiguration"]
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchBucket", "404"):
            fail(f"Bucket {PRIMARY} does not exist. Run Apply and fix any errors it reports.")
        fail(f"{PRIMARY} has no replication configuration yet. Run Apply and fix any errors it reports. ({code})")
    rules = [rule for rule in config.get("Rules", []) if rule.get("Status") == "Enabled"]
    expect(rules, "The replication configuration has no enabled rule.")
    for rule in rules:
        if rule.get("Destination", {}).get("Bucket") == f"arn:aws:s3:::{DR}":
            return config, rule
    fail(f"No enabled rule replicates into arn:aws:s3:::{DR}.")


def rule_prefix(rule):
    if "Filter" in rule:
        flt = rule["Filter"]
        return flt.get("Prefix", flt.get("And", {}).get("Prefix", ""))
    return rule.get("Prefix", "")


step = sys.argv[1]

if step == "region":
    location = bucket_call("get_bucket_location", DR, "Cannot read the bucket's Region").get("LocationConstraint")
    region = location or "us-east-1"
    expect(region == DR_REGION,
           f"{DR} is in {region}. Create it (and its settings) with `provider = aws.dr` so it lands in {DR_REGION}.")
    print(f"{DR} is in {DR_REGION}")

elif step == "versioning":
    for bucket in (PRIMARY, DR):
        status = bucket_call("get_bucket_versioning", bucket, "Cannot read versioning").get("Status")
        expect(status == "Enabled",
               f"Versioning on {bucket} is {status or 'not configured'}. Replication needs it on both buckets.")
    print("Both buckets are versioned")

elif step == "trust":
    document = as_document(get_role()["AssumeRolePolicyDocument"])
    trusted = []
    for statement in as_list(document.get("Statement", [])):
        if statement.get("Effect") != "Allow":
            continue
        if not matches(statement.get("Action", []), "sts:AssumeRole", case_sensitive=False):
            continue
        principal = statement.get("Principal", {})
        if isinstance(principal, dict):
            trusted += as_list(principal.get("Service", []))
    expect(trusted, f"The trust policy of {ROLE} lets no AWS service assume the role.")
    expect("s3.amazonaws.com" in trusted,
           f"The role trusts {', '.join(trusted)}, but it is Amazon S3 that replicates objects.")
    print("Amazon S3 can assume the replication role")

elif step == "permissions":
    get_role()
    statements = role_statements()
    expect(statements, f"{ROLE} has no permissions policy.")
    needed = [
        ("s3:GetReplicationConfiguration", f"arn:aws:s3:::{PRIMARY}"),
        ("s3:ListBucket", f"arn:aws:s3:::{PRIMARY}"),
        ("s3:GetObjectVersionForReplication", f"arn:aws:s3:::{PRIMARY}/{PREFIX}2026/order-1.csv"),
        ("s3:ReplicateObject", f"arn:aws:s3:::{DR}/{PREFIX}2026/order-1.csv"),
        ("s3:ReplicateDelete", f"arn:aws:s3:::{DR}/{PREFIX}2026/order-1.csv"),
        ("s3:ReplicateTags", f"arn:aws:s3:::{DR}/{PREFIX}2026/order-1.csv"),
    ]
    for action, resource in needed:
        expect(allowed(statements, action, resource), f"The role is not allowed {action} on {resource}.")
    too_much = [
        ("s3:DeleteObject", f"arn:aws:s3:::{PRIMARY}/{PREFIX}2026/order-1.csv"),
        ("s3:PutObject", f"arn:aws:s3:::{DR}/{PREFIX}2026/order-1.csv"),
        ("s3:DeleteBucket", f"arn:aws:s3:::{DR}"),
        ("s3:ReplicateObject", "arn:aws:s3:::some-other-bucket/file"),
    ]
    for action, resource in too_much:
        expect(not allowed(statements, action, resource),
               f"The role is also allowed {action} on {resource}. Grant only what replication needs.")
    print("The role can read the source and replicate into the DR bucket, and nothing more")

elif step == "rule":
    config, rule = replication_rule()
    role_arn = get_role()["Arn"]
    expect(config.get("Role") == role_arn, f"The replication configuration uses {config.get('Role')}, not {role_arn}.")
    prefix = rule_prefix(rule)
    expect(prefix == PREFIX,
           f"The rule replicates {'every object' if not prefix else f'objects under {prefix}'}; "
           f"expected only objects under {PREFIX} (a filter with that prefix).")
    storage = rule["Destination"].get("StorageClass", "STANDARD (the default)")
    expect(storage == "STANDARD_IA", f"Copies are stored as {storage}; expected STANDARD_IA.")
    print(f"Objects under {PREFIX} replicate to {DR} as Standard-IA")

elif step == "deletes":
    _, rule = replication_rule()
    expect("Filter" in rule,
           "Delete marker replication needs the current rule format: add a filter block to the rule.")
    status = rule.get("DeleteMarkerReplication", {}).get("Status", "Disabled")
    expect(status == "Enabled", f"Delete marker replication is {status}.")
    print("Delete markers replicate to the DR bucket")

elif step == "rtc":
    _, rule = replication_rule()
    destination = rule["Destination"]
    rtc = destination.get("ReplicationTime", {})
    expect(rtc.get("Status") == "Enabled", "Replication Time Control is off.")
    expect(rtc.get("Time", {}).get("Minutes") == 15, "Replication Time Control must use 15 minutes.")
    metrics = destination.get("Metrics", {})
    expect(metrics.get("Status") == "Enabled", "Replication metrics are off. RTC requires them.")
    expect(metrics.get("EventThreshold", {}).get("Minutes") == 15, "The metrics event threshold must be 15 minutes.")
    print("Replication Time Control and metrics are on (15 minutes)")

else:
    fail(f"Unknown step {step}")
