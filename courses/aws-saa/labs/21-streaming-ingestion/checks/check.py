"""Checks for the streaming ingestion lab.

Usage: check.py stream|source|destination|latency|role|end-to-end
"""

import fnmatch
import gzip
import json
import re
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

STREAM = "saa-clicks"
DELIVERY = "saa-clicks-to-lake"
BUCKET = "saa-clickstream-lake"
PREFIX = "raw/clicks/"

kinesis = aws("kinesis")
firehose = aws("firehose")
s3 = aws("s3")


def as_list(value):
    return value if isinstance(value, list) else [value]


def stream():
    try:
        return kinesis.describe_stream_summary(StreamName=STREAM)["StreamDescriptionSummary"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            fail(f"There is no stream named {STREAM}. Run Apply and fix any errors it reports.")
        raise


def delivery():
    try:
        return firehose.describe_delivery_stream(DeliveryStreamName=DELIVERY)["DeliveryStreamDescription"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            fail(f"There is no Firehose stream named {DELIVERY}. Run Apply and fix any errors it reports.")
        raise


def s3_destination(description):
    destination = description["Destinations"][0]
    expect("ExtendedS3DestinationDescription" in destination, f"{DELIVERY} doesn't deliver to Amazon S3. Use "
           "destination = \"extended_s3\".")
    return destination["ExtendedS3DestinationDescription"]


def role_statements(role_arn):
    iam = aws("iam")
    name = role_arn.split("/")[-1]
    statements = []
    try:
        for policy_name in iam.list_role_policies(RoleName=name)["PolicyNames"]:
            document = iam.get_role_policy(RoleName=name, PolicyName=policy_name)["PolicyDocument"]
            document = json.loads(document) if isinstance(document, str) else document
            statements += as_list(document.get("Statement", []))
        for attached in iam.list_attached_role_policies(RoleName=name)["AttachedPolicies"]:
            policy = iam.get_policy(PolicyArn=attached["PolicyArn"])["Policy"]
            version = iam.get_policy_version(PolicyArn=attached["PolicyArn"], VersionId=policy["DefaultVersionId"])
            document = version["PolicyVersion"]["Document"]
            document = json.loads(document) if isinstance(document, str) else document
            statements += as_list(document.get("Statement", []))
    except ClientError:
        fail(f"Cannot read the policies of role {name}. Run Apply and fix any errors it reports.")
    return statements


def allowed(statements, action, resource):
    def matches(patterns, value):
        return any(fnmatch.fnmatchcase(value.lower(), p.lower()) for p in as_list(patterns))

    decision = False
    for st in statements:
        if not matches(st.get("Action", []), action) or not matches(st.get("Resource", []), resource):
            continue
        if st.get("Effect") == "Deny":
            return False
        decision = True
    return decision


step = sys.argv[1]

if step == "stream":
    summary = stream()
    mode = summary.get("StreamModeDetails", {}).get("StreamMode", "PROVISIONED")
    expect(mode == "ON_DEMAND", f"The stream uses provisioned mode with {summary.get('OpenShardCount')} shard(s) — "
           "each takes at most 1 MB or 1,000 records per second. Traffic is unpredictable, so use on-demand mode, "
           "which adds capacity automatically.")
    hours = summary["RetentionPeriodHours"]
    expect(hours >= 168, f"Records are kept for {hours} hours. Keep them for 7 days (168 hours), so consumers can "
           "replay them after an outage.")
    expect(summary.get("EncryptionType") == "KMS", "Records aren't encrypted at rest. Set encryption_type = \"KMS\" "
           "with the key alias/aws/kinesis.")
    print(f"{STREAM} scales on demand, keeps records for {hours} hours and encrypts them with KMS")

elif step == "source":
    description = delivery()
    expect(description["DeliveryStreamType"] == "KinesisStreamAsSource", f"{DELIVERY} takes records sent directly "
           "to it. Read them from the stream with a kinesis_source_configuration block.")
    source = description.get("Source", {}).get("KinesisStreamSourceDescription", {})
    expect(source.get("KinesisStreamARN") == stream()["StreamARN"], f"{DELIVERY} reads from "
           f"{source.get('KinesisStreamARN')}; it should read from {STREAM}.")
    print(f"{DELIVERY} reads every record from {STREAM}")

elif step == "destination":
    destination = s3_destination(delivery())
    expect(destination["BucketARN"] == f"arn:aws:s3:::{BUCKET}", f"Files go to {destination['BucketARN']}; write "
           f"them to {BUCKET}.")
    prefix = destination.get("Prefix", "")
    expect(prefix.startswith(PREFIX), f"The prefix is '{prefix}'. Write click files under {PREFIX}.")
    for part, fmt in (("year", "yyyy"), ("month", "MM"), ("day", "dd")):
        expect(re.search(rf"{part}=!\{{timestamp:{fmt}\}}", prefix), f"The prefix '{prefix}' isn't partitioned by "
               f"date. Add Hive-style parts such as {part}=!{{timestamp:{fmt}}}, so queries can skip other days.")
    errors = destination.get("ErrorOutputPrefix", "")
    expect(errors and not errors.startswith(PREFIX), "Records that fail to deliver need their own place. Set "
           "error_output_prefix to a prefix outside raw/clicks/, such as errors/clicks/.")
    compression = destination.get("CompressionFormat", "UNCOMPRESSED")
    expect(compression != "UNCOMPRESSED", "Files are written uncompressed. Use GZIP: click events are text and "
           "shrink several times, so storage and query scans cost less.")
    print(f"Clicks land in s3://{BUCKET}/{prefix} as {compression} files; failures go to {errors}")

elif step == "latency":
    hints = s3_destination(delivery()).get("BufferingHints", {})
    interval, size = hints.get("IntervalInSeconds", 300), hints.get("SizeInMBs", 5)
    expect(interval <= 15, f"Firehose waits up to {interval} seconds before writing a file. The dashboard needs "
           "events in S3 within 15 seconds.")
    expect(size >= 64, f"The buffer holds {size} MiB. During bursts, a 64 MiB buffer writes fewer, larger files, "
           "which are cheaper to store and faster to query.")
    print(f"Firehose writes a file every {interval} seconds, or sooner when {size} MiB have arrived")

elif step == "role":
    description = delivery()
    source_role = description.get("Source", {}).get("KinesisStreamSourceDescription", {}).get("RoleARN")
    destination_role = s3_destination(description)["RoleARN"]
    stream_arn = stream()["StreamARN"]
    account = stream_arn.split(":")[4]
    reader = role_statements(source_role)
    writer = role_statements(destination_role)
    expect(allowed(reader, "kinesis:GetRecords", stream_arn) and allowed(reader, "kinesis:GetShardIterator",
           stream_arn), f"The Firehose role can't read {STREAM}. Allow kinesis:DescribeStream, GetShardIterator, "
           "GetRecords and ListShards on the stream's ARN.")
    expect(not allowed(reader, "kinesis:GetRecords", f"arn:aws:kinesis:us-east-1:{account}:stream/payments"),
           "The Firehose role can read every stream in the account. Limit the Kinesis actions to the clicks stream.")
    expect(allowed(writer, "s3:PutObject", f"arn:aws:s3:::{BUCKET}/{PREFIX}x.gz"), f"The Firehose role can't write "
           f"to {BUCKET}. Allow s3:PutObject on its objects.")
    expect(not allowed(writer, "s3:PutObject", "arn:aws:s3:::saa-finance-reports/x"), "The Firehose role can write "
           f"to every bucket. Limit the S3 actions to {BUCKET}.")
    expect(not allowed(writer, "s3:DeleteObject", f"arn:aws:s3:::{BUCKET}/{PREFIX}x.gz"), "The Firehose role can "
           "delete files from the lake; it only needs to write them.")
    print("The Firehose role can only read the clicks stream and write to the lake")

elif step == "end-to-end":
    stream()
    delivery()
    marker = uuid.uuid4().hex
    started = datetime.now(UTC) - timedelta(seconds=5)
    kinesis.put_record(StreamName=STREAM, PartitionKey=marker,
                       Data=json.dumps({"page": "/checkout", "check": marker}).encode() + b"\n")
    deadline = time.time() + 30
    while time.time() < deadline:
        time.sleep(2)
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=PREFIX)
        for obj in (o for page in pages for o in page.get("Contents", [])):
            if obj["LastModified"] < started:
                continue
            body = s3.get_object(Bucket=BUCKET, Key=obj["Key"])["Body"].read()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            if marker.encode() in body:
                seconds = int((obj["LastModified"] - started).total_seconds()) - 5
                print(f"A test click reached s3://{BUCKET}/{obj['Key']} after about {max(seconds, 1)} seconds")
                sys.exit(0)
    fail(f"A test click put into {STREAM} didn't reach s3://{BUCKET}/{PREFIX} within 30 seconds. Check the "
         "checks above: the Firehose stream's source, prefix and buffering interval.")

else:
    fail(f"Unknown step {step}")
