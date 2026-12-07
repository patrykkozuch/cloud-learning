"""Checks for the storage costs lab.

Usage: check.py tiers|versions|uploads|documents|volume|table
"""

import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

LOGS = "saa-orders-logs"
DOCUMENTS = "saa-orders-documents"
VOLUME = "saa-orders-reports"
TABLE = "saa-orders-audit"

s3 = aws("s3")


def rules(bucket):
    """Enabled lifecycle rules of a bucket that apply to every object."""
    try:
        found = s3.get_bucket_lifecycle_configuration(Bucket=bucket).get("Rules", [])
    except ClientError as error:
        if error.response["Error"].get("Code") == "NoSuchBucket":
            fail(f"No bucket named {bucket}. Run Apply and fix any errors it reports.")
        fail(f"{bucket} has no lifecycle configuration yet.")
    return [rule for rule in found if rule.get("Status") == "Enabled" and applies_to_all(rule)]


def applies_to_all(rule):
    if rule.get("Prefix"):
        return False
    narrowing = {key: value for key, value in (rule.get("Filter") or {}).items() if key != "Prefix"}
    return not narrowing and not (rule.get("Filter") or {}).get("Prefix")


def transitions(bucket):
    found = {}
    for rule in rules(bucket):
        for transition in rule.get("Transitions", []):
            found[transition.get("StorageClass")] = transition.get("Days")
    return found


def first(bucket, key):
    for rule in rules(bucket):
        if rule.get(key):
            return rule[key]
    return {}


def abort_days(bucket):
    return first(bucket, "AbortIncompleteMultipartUpload").get("DaysAfterInitiation")


step = sys.argv[1] if len(sys.argv) > 1 else ""

if step == "tiers":
    expect(rules(LOGS), f"{LOGS} has no enabled lifecycle rule for all of its objects. Use an empty filter {{}} "
           "so the rule covers the whole bucket.")
    found = transitions(LOGS)
    expect(found.get("STANDARD_IA") == 30, f"Logs should move to STANDARD_IA after 30 days: troubleshooting reads "
           f"them in the first weeks, rarely afterwards. Transitions found: {found or 'none'}.")
    if "GLACIER" in found or "GLACIER_IR" in found:
        fail("Auditors give two days' notice, so the logs can go straight to the cheapest class, DEEP_ARCHIVE "
             "(standard retrievals finish within 12 hours), instead of a Glacier class.")
    expect(found.get("DEEP_ARCHIVE") == 90, f"Logs should move to DEEP_ARCHIVE after 90 days. Transitions found: "
           f"{found}.")
    days = first(LOGS, "Expiration").get("Days")
    expect(days == 730, f"Logs should be deleted after 2 years (730 days), not {days or 'never'}.")
    print(f"{LOGS}: Standard for 30 days, Standard-IA until day 90, Deep Archive until day 730, then deleted")

elif step == "versions":
    status = s3.get_bucket_versioning(Bucket=LOGS).get("Status")
    expect(status == "Enabled", f"Versioning on {LOGS} is {status or 'off'}; keep it enabled.")
    days = first(LOGS, "NoncurrentVersionExpiration").get("NoncurrentDays")
    expect(days, "Replaced log files stay forever as noncurrent versions, and you pay for each. Add a "
           "noncurrent_version_expiration block to the rule.")
    expect(days == 30, f"Noncurrent versions should be deleted 30 days after they're replaced, not {days}.")
    print(f"{LOGS}: replaced versions are deleted after 30 days")

elif step == "uploads":
    for bucket in (LOGS, DOCUMENTS):
        days = abort_days(bucket)
        expect(days, f"{bucket} keeps the parts of failed multipart uploads forever, invisible in listings but "
               "billed. Add an abort_incomplete_multipart_upload block to a rule that covers the whole bucket.")
        expect(days == 7, f"{bucket} aborts incomplete multipart uploads after {days} days. Use 7.")
    print(f"{LOGS} and {DOCUMENTS} abort incomplete multipart uploads after 7 days")

elif step == "documents":
    found = transitions(DOCUMENTS)
    expect(found.get("INTELLIGENT_TIERING") == 0, f"Documents should move to INTELLIGENT_TIERING on day 0. "
           f"Transitions found: {found or 'none'}.")
    others = sorted(set(found) - {"INTELLIGENT_TIERING"})
    expect(not others, f"Documents must stay instantly downloadable, so don't move them to {', '.join(others)}.")
    configs = s3.list_bucket_intelligent_tiering_configurations(Bucket=DOCUMENTS)
    for config in configs.get("IntelligentTieringConfigurationList", []):
        tiers = [tier.get("AccessTier") for tier in config.get("Tierings", [])]
        expect(config.get("Status") != "Enabled" or not tiers, f"The Intelligent-Tiering configuration "
               f"{config.get('Id')} moves unused documents to {', '.join(tiers)}. Objects there must be restored "
               "before anyone can download them, which takes hours: remove it.")
    print(f"{DOCUMENTS}: Intelligent-Tiering from day 0, without the archive tiers")

elif step == "volume":
    volumes = aws("ec2").describe_volumes(Filters=[{"Name": "tag:Name", "Values": [VOLUME]}])["Volumes"]
    volumes = [v for v in volumes if v.get("State") not in ("deleting", "deleted")]
    expect(volumes, f"No EBS volume tagged Name = {VOLUME}. Run Apply and fix any errors it reports.")
    volume = volumes[0]
    expect(volume.get("VolumeType") == "gp3", f"{VOLUME} is still {volume.get('VolumeType')}. gp3 costs about 20% "
           "less per GB and gives 3,000 IOPS at any size.")
    expect(volume.get("Size") == 500, f"{VOLUME} is {volume.get('Size')} GiB. Keep it at 500 GiB.")
    expect(volume.get("Iops") == 3000 and volume.get("Throughput") == 125, f"{VOLUME} has {volume.get('Iops')} "
           f"IOPS and {volume.get('Throughput')} MB/s. Use the included baseline: 3,000 IOPS and 125 MB/s.")
    print(f"{VOLUME} is a 500 GiB gp3 volume with 3,000 IOPS and 125 MB/s")

elif step == "table":
    try:
        table = aws("dynamodb").describe_table(TableName=TABLE)["Table"]
    except ClientError:
        fail(f"No table named {TABLE}. Run Apply and fix any errors it reports.")
    table_class = table.get("TableClassSummary", {}).get("TableClass", "STANDARD")
    expect(table_class == "STANDARD_INFREQUENT_ACCESS", f"{TABLE} uses the {table_class} table class. For a table "
           "whose storage costs more than its reads and writes, use STANDARD_INFREQUENT_ACCESS.")
    print(f"{TABLE} uses the Standard-IA table class")

else:
    fail(f"Unknown step {step!r}. {__doc__}")
