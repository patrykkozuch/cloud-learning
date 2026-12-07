"""Checks for the data lake lab. Usage: check.py bucket|lifecycle|table|partition|quality"""

import re
import sys

from cloudlearn.checks import aws, expect, fail

BUCKET = "ml-data-lake"
DATABASE = "ml_lake"
TABLE = "transactions"
DAY = "2026-12-01"
RULESET = "transactions-quality"
LOCATION = f"s3://{BUCKET}/curated/transactions/"

step = sys.argv[1]
s3 = aws("s3")
glue = aws("glue")


def same_location(a: str, b: str) -> bool:
    return a.rstrip("/") == b.rstrip("/")


def bucket_exists() -> None:
    names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
    expect(BUCKET in names, f"Bucket {BUCKET!r} not found. Did you run Apply?")


def get_table() -> dict:
    try:
        return glue.get_table(DatabaseName=DATABASE, Name=TABLE)["Table"]
    except glue.exceptions.EntityNotFoundException:
        fail(f"Table {DATABASE}.{TABLE} not found in the Glue Data Catalog. Did you run Apply?")


if step == "bucket":
    bucket_exists()
    status = s3.get_bucket_versioning(Bucket=BUCKET).get("Status")
    expect(status == "Enabled", f"Versioning is {status or 'not enabled'}; set it to Enabled (TODO 1)")

    rules = s3.get_bucket_encryption(Bucket=BUCKET)["ServerSideEncryptionConfiguration"]["Rules"]
    default = rules[0].get("ApplyServerSideEncryptionByDefault", {})
    expect(default.get("SSEAlgorithm") == "aws:kms",
           f"Default encryption is {default.get('SSEAlgorithm')}; use aws:kms with your key (TODO 2)")
    key_arn = aws("kms").describe_key(KeyId="alias/ml-data-lake")["KeyMetadata"]["Arn"]
    configured = default.get("KMSMasterKeyID", "")
    expect(configured in (key_arn, key_arn.split("/")[-1]),
           "Default encryption doesn't use the alias/ml-data-lake key; set kms_master_key_id to its ARN (TODO 2)")
    expect(rules[0].get("BucketKeyEnabled") is True, "S3 Bucket Keys are off; set bucket_key_enabled = true (TODO 2)")

    try:
        block = s3.get_public_access_block(Bucket=BUCKET)["PublicAccessBlockConfiguration"]
    except s3.exceptions.ClientError:
        fail("The bucket has no public access block (TODO 3)")
    off = [name for name, value in block.items() if value is not True]
    expect(not off, f"These public access block settings are not true: {', '.join(off)} (TODO 3)")
    print("Versioned, encrypted with alias/ml-data-lake and Bucket Keys, and private")

elif step == "lifecycle":
    bucket_exists()
    try:
        rules = s3.get_bucket_lifecycle_configuration(Bucket=BUCKET)["Rules"]
    except s3.exceptions.ClientError:
        fail("The bucket has no lifecycle configuration. Did you run Apply?")
    rules = [r for r in rules if r.get("Status") == "Enabled"]

    def prefix(rule: dict) -> str:
        flt = rule.get("Filter", {})
        return flt.get("Prefix", flt.get("And", {}).get("Prefix", rule.get("Prefix", "")))

    raw = [r for r in rules if prefix(r) == "raw/"]
    expect(raw, "No enabled lifecycle rule filters on the raw/ prefix")
    transitions = {(t.get("Days"), t.get("StorageClass")) for r in raw for t in r.get("Transitions", [])}
    expect((30, "STANDARD_IA") in transitions, "raw/ data should move to STANDARD_IA after 30 days")
    expect((180, "GLACIER") in transitions, "raw/ data should move to GLACIER after 180 days (TODO 4a)")

    noncurrent = [r for r in rules if prefix(r) == "" and "NoncurrentVersionExpiration" in r]
    expect(noncurrent, "No rule for all objects expires noncurrent versions (TODO 4b)")
    days = noncurrent[0]["NoncurrentVersionExpiration"].get("NoncurrentDays")
    expect(days == 30, f"Noncurrent versions expire after {days} days; expected 30 (TODO 4b)")
    print("raw/ moves to STANDARD_IA at 30 days and GLACIER at 180; old versions expire after 30 days")

elif step == "table":
    table = get_table()
    keys = [(k["Name"], k["Type"].lower()) for k in table.get("PartitionKeys", [])]
    expect(keys == [("dt", "string")], f"Partition keys are {keys or 'none'}; expected one string key named dt (TODO 5a)")
    sd = table["StorageDescriptor"]
    expect(same_location(sd.get("Location", ""), LOCATION), f"Table location is {sd.get('Location')}; expected {LOCATION}")
    serde = sd.get("SerdeInfo", {}).get("SerializationLibrary", "")
    expect("parquet" in serde.lower(), f"SerDe is {serde or 'not set'}; use the Parquet SerDe (TODO 5b)")
    expect("parquet" in sd.get("InputFormat", "").lower() and "parquet" in sd.get("OutputFormat", "").lower(),
           "Input and output formats must be the Parquet formats (TODO 5b)")
    columns = {c["Name"]: c["Type"].lower() for c in sd.get("Columns", [])}
    wanted = {"transaction_id": "string", "customer_id": "string", "amount": "double",
              "merchant_category": "string", "is_fraud": "int"}
    missing = [f"{n} ({t})" for n, t in wanted.items() if columns.get(n) != t]
    expect(not missing, f"Missing or mistyped columns: {', '.join(missing)} (TODO 5c)")
    print("transactions is a Parquet table partitioned by dt with the five expected columns")

elif step == "partition":
    get_table()
    try:
        part = glue.get_partition(DatabaseName=DATABASE, TableName=TABLE, PartitionValues=[DAY])["Partition"]
    except glue.exceptions.EntityNotFoundException:
        fail(f"No partition dt={DAY} is registered (TODO 6)")
    location = part.get("StorageDescriptor", {}).get("Location", "")
    expect(same_location(location, f"{LOCATION}dt={DAY}/"),
           f"The partition points to {location or 'nothing'}; expected {LOCATION}dt={DAY}/")
    print(f"Partition dt={DAY} points to its folder")

elif step == "quality":
    try:
        ruleset = glue.get_data_quality_ruleset(Name=RULESET)
    except glue.exceptions.EntityNotFoundException:
        fail(f"Data quality ruleset {RULESET!r} not found. Did you run Apply?")
    target = ruleset.get("TargetTable", {})
    expect((target.get("DatabaseName"), target.get("TableName")) == (DATABASE, TABLE),
           f"The ruleset should target {DATABASE}.{TABLE}")
    text = " ".join(ruleset.get("Ruleset", "").split())
    wanted = {
        'IsComplete "transaction_id"': r'IsComplete\s+"transaction_id"',
        'IsUnique "transaction_id"': r'IsUnique\s+"transaction_id"',
        'Completeness "customer_id" > 0.99': r'Completeness\s+"customer_id"\s*>=?\s*0\.99',
        'ColumnValues "amount" >= 0': r'ColumnValues\s+"amount"\s*>=\s*0\b',
        'ColumnValues "merchant_category" in [...]': r'ColumnValues\s+"merchant_category"\s+in\s*\[',
    }
    missing = [label for label, pattern in wanted.items() if not re.search(pattern, text)]
    expect(not missing, "Missing rules: " + "; ".join(missing) + " (TODO 7)")
    categories = set(re.findall(r'"(\w+)"', text.split('"merchant_category"', 1)[1].split("]", 1)[0]))
    expected = {"grocery", "travel", "electronics", "other"}
    expect(categories == expected, f"merchant_category should allow exactly {sorted(expected)}; found {sorted(categories)}")
    print("The ruleset checks completeness, uniqueness, value ranges and allowed categories")

else:
    fail(f"unknown step {step!r}")
