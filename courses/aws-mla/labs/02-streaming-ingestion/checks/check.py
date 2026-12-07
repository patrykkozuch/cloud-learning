"""Checks for the streaming ingestion lab.

Usage: check.py stream|firehose|producer|stream-data|consumer|landed
"""

import gzip
import importlib
import json
import re
import sys
import time
import traceback
from urllib.parse import unquote

from cloudlearn.checks import aws, expect, fail, workspace

STREAM = "clickstream"
DELIVERY = "clicks-to-s3"
BUCKET = "ml-stream-landing"
ROLE = "clicks-firehose"

# Learner code must not really sleep during the checks; record the delays instead.
SLEEPS: list[float] = []
time.sleep = SLEEPS.append  # type: ignore[assignment]

step = sys.argv[1]


def load(module: str):
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module(module)
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"{module}.py could not be imported:\n{traceback.format_exc(limit=2)}")


def read_stream() -> list[bytes]:
    kinesis = aws("kinesis")
    data = []
    for shard in kinesis.list_shards(StreamName=STREAM)["Shards"]:
        iterator = kinesis.get_shard_iterator(StreamName=STREAM, ShardId=shard["ShardId"],
                                              ShardIteratorType="TRIM_HORIZON")["ShardIterator"]
        while iterator:
            response = kinesis.get_records(ShardIterator=iterator, Limit=1000)
            data += [r["Data"] for r in response["Records"]]
            if not response["Records"]:
                break
            iterator = response.get("NextShardIterator")
    return data


class FakeKinesis:
    """Fails the first `fail_first` records of the first call, or every record if always_fail."""

    def __init__(self, fail_first: int = 0, always_fail: bool = False):
        self.calls: list[list[bytes]] = []
        self.fail_first = fail_first
        self.always_fail = always_fail
        self.stored: list[bytes] = []

    def put_records(self, StreamName, Records):  # noqa: N803 - boto3 argument names
        expect(StreamName == STREAM, f"put_records was called with StreamName={StreamName!r}")
        self.calls.append([r["Data"] for r in Records])
        results = []
        for i, record in enumerate(Records):
            if self.always_fail or (len(self.calls) == 1 and i < self.fail_first):
                results.append({"ErrorCode": "ProvisionedThroughputExceededException", "ErrorMessage": "Rate exceeded"})
            else:
                self.stored.append(record["Data"])
                results.append({"SequenceNumber": str(len(self.stored)), "ShardId": "shardId-000000000000"})
        failed = sum("ErrorCode" in r for r in results)
        return {"FailedRecordCount": failed, "Records": results}


class FakeFirehose:
    def __init__(self, fail_first: int = 0, always_fail: bool = False):
        self.calls: list[list[bytes]] = []
        self.fail_first = fail_first
        self.always_fail = always_fail
        self.stored: list[bytes] = []

    def put_record_batch(self, DeliveryStreamName, Records):  # noqa: N803
        expect(DeliveryStreamName == DELIVERY, f"put_record_batch was called with {DeliveryStreamName!r}")
        self.calls.append([r["Data"] for r in Records])
        results = []
        for i, record in enumerate(Records):
            if self.always_fail or (len(self.calls) == 1 and i < self.fail_first):
                results.append({"ErrorCode": "ServiceUnavailableException", "ErrorMessage": "Slow down"})
            else:
                self.stored.append(record["Data"])
                results.append({"RecordId": str(len(self.stored))})
        return {"FailedPutCount": sum("ErrorCode" in r for r in results), "RequestResponses": results}


def check_retry_logic(name: str, fake_cls, call) -> None:
    """Shared test for producer.send_with_retries and consumer.deliver."""
    fake = fake_cls(fail_first=3)
    result = call(fake, 1200)
    sizes = [len(c) for c in fake.calls]
    expect(max(sizes) <= 500, f"{name} sent {max(sizes)} records in one call; the API accepts at most 500 per call")
    expect(len(fake.stored) == 1200 and len(set(fake.stored)) == 1200,
           f"After a partial failure, {len(set(fake.stored))} of 1,200 records were stored; resend the failed ones")
    expect(sum(sizes) == 1203,
           f"{name} sent {sum(sizes)} records in total for 1,200 records with 3 failures; resend only the failed records (1,203 expected)")
    expect(result == 1200, f"{name} returned {result!r}; it should return the number of records written (1200)")
    expect(SLEEPS and SLEEPS[0] > 0, f"{name} should wait (time.sleep) before resending failed records")

    SLEEPS.clear()
    always = fake_cls(always_fail=True)
    try:
        call(always, 10)
    except Exception:  # noqa: BLE001 - any exception is a clear failure signal
        pass
    else:
        fail(f"When records keep failing, {name} should give up after a few attempts and raise an exception")
    expect(2 <= len(always.calls) <= 10, f"{name} made {len(always.calls)} attempts for records that always fail; use a small maximum (for example 5)")
    expect(all(b > a for a, b in zip(SLEEPS, SLEEPS[1:], strict=False)),
           f"Waits between attempts were {SLEEPS}; they should grow (exponential backoff)")


if step == "stream":
    try:
        summary = aws("kinesis").describe_stream_summary(StreamName=STREAM)["StreamDescriptionSummary"]
    except Exception:  # noqa: BLE001
        fail(f"Stream {STREAM!r} not found. Did you run Apply?")
    mode = summary.get("StreamModeDetails", {}).get("StreamMode")
    expect(mode == "ON_DEMAND", f"The stream's capacity mode is {mode}; use ON_DEMAND (TODO 1)")
    hours = summary.get("RetentionPeriodHours")
    expect(hours == 48, f"Records are kept for {hours} hours; keep them for 48 so consumers can replay (TODO 1)")
    print("clickstream is on-demand and keeps records for 48 hours")

elif step == "firehose":
    firehose = aws("firehose")
    try:
        desc = firehose.describe_delivery_stream(DeliveryStreamName=DELIVERY)["DeliveryStreamDescription"]
    except Exception:  # noqa: BLE001
        fail(f"Delivery stream {DELIVERY!r} not found. Did you run Apply?")
    s3 = desc["Destinations"][0].get("ExtendedS3DestinationDescription", {})
    expect(s3.get("BucketARN") == f"arn:aws:s3:::{BUCKET}", f"Firehose should deliver to {BUCKET}")
    prefix = s3.get("Prefix", "")
    expect(re.fullmatch(r"clicks/year=!\{timestamp:yyyy\}/month=!\{timestamp:MM\}/day=!\{timestamp:dd\}/", prefix),
           f"Prefix is {prefix!r}; expected clicks/year=!{{timestamp:yyyy}}/month=!{{timestamp:MM}}/day=!{{timestamp:dd}}/ (TODO 2)")
    errors = s3.get("ErrorOutputPrefix", "")
    expect("!{firehose:error-output-type}" in errors,
           "Set an error_output_prefix that includes !{firehose:error-output-type}, so failed records land apart from good data (TODO 2)")
    expect(s3.get("CompressionFormat") == "GZIP", f"Compression is {s3.get('CompressionFormat')}; use GZIP (TODO 2)")
    role = aws("iam").get_role(RoleName=ROLE)["Role"]
    expect(s3.get("RoleARN") == role["Arn"], f"Firehose should use the {ROLE} role")
    trust = role["AssumeRolePolicyDocument"]
    trust = json.loads(unquote(trust)) if isinstance(trust, str) else trust
    expect("firehose.amazonaws.com" in json.dumps(trust), "The role's trust policy must allow firehose.amazonaws.com")
    print("Firehose writes GZIP files to Hive-style date folders, with errors kept apart")

elif step == "producer":
    producer = load("producer")
    expect(hasattr(producer, "send_with_retries"), "producer.py has no send_with_retries function")
    entries = [{"Data": f"record-{i}".encode(), "PartitionKey": f"u{i % 7}"} for i in range(1200)]
    check_retry_logic("send_with_retries", FakeKinesis,
                      lambda fake, n: producer.send_with_retries(fake, STREAM, entries[:n]))
    print("send_with_retries batches by 500, resends only failed records with growing waits, and gives up eventually")

elif step == "stream-data":
    try:
        records = read_stream()
    except Exception:  # noqa: BLE001
        fail(f"Stream {STREAM!r} not found. Did you run Apply?")
    expect(len(records) >= 300, f"The stream holds {len(records)} records; click **Run producer** to send the 300 events")
    print(f"The stream holds {len(records)} click events")

elif step == "consumer":
    consumer = load("consumer")
    for fn in ("enrich", "deliver"):
        expect(hasattr(consumer, fn), f"consumer.py has no {fn} function")
    good = consumer.enrich(b'{"event_id": "e1", "user_id": "u1", "page": "CHECKOUT", "ts": "2026-12-01T18:30:00+00:00", "price": 10.5}')
    expect(isinstance(good, dict), "enrich() should return a dict for a valid event")
    expect(good.get("page") == "checkout", f"enrich() should lower-case the page; got {good.get('page')!r}")
    expect(good.get("event_date") == "2026-12-01", f"event_date should be 2026-12-01; got {good.get('event_date')!r}")
    expect(good.get("event_hour") == 18, f"event_hour should be 18; got {good.get('event_hour')!r}")
    expect(good.get("is_checkout") is True, f"is_checkout should be True for a checkout page; got {good.get('is_checkout')!r}")
    expect(good.get("user_id") == "u1" and good.get("price") == 10.5, "enrich() should keep the original fields")
    for label, raw in [
        ("invalid JSON", b"{not json"),
        ("a missing user_id", b'{"event_id": "e2", "page": "home", "ts": "2026-12-01T10:00:00+00:00"}'),
        ("an unparseable timestamp", b'{"event_id": "e3", "user_id": "u2", "page": "home", "ts": "yesterday"}'),
    ]:
        expect(consumer.enrich(raw) is None, f"enrich() should return None (drop the event) for {label}")
    events = [{"event_id": f"e{i}", "n": i} for i in range(1200)]
    check_retry_logic("deliver", FakeFirehose,
                      lambda fake, n: consumer.deliver(fake, DELIVERY, events[:n]))
    probe = FakeFirehose()
    consumer.deliver(probe, DELIVERY, events[:3])
    expect(all(data.endswith(b"\n") for data in probe.stored),
           "Each Firehose record should end with a newline, so the S3 files hold one JSON object per line")
    print("enrich() cleans and adds features; deliver() batches, retries and writes JSON lines")

elif step == "landed":
    s3 = aws("s3")
    try:
        objects = s3.list_objects_v2(Bucket=BUCKET, Prefix="clicks/").get("Contents", [])
    except Exception:  # noqa: BLE001
        fail(f"Bucket {BUCKET!r} not found. Did you run Apply?")
    expect(objects, "No files under clicks/ yet. Run the producer, then the consumer, and wait a few seconds")
    lines = []
    for obj in objects:
        expect(re.match(r"clicks/year=\d{4}/month=\d{2}/day=\d{2}/", obj["Key"]),
               f"{obj['Key']} is not in a year=/month=/day= folder (TODO 2)")
        body = s3.get_object(Bucket=BUCKET, Key=obj["Key"])["Body"].read()
        try:
            body = gzip.decompress(body)
        except OSError:
            fail(f"{obj['Key']} is not GZIP-compressed (TODO 2)")
        lines += [line for line in body.decode().splitlines() if line.strip()]
    try:
        records = [json.loads(line) for line in lines]
    except ValueError:
        fail("Landed files don't hold one JSON object per line; end each Firehose record with a newline")
    expect(len(records) >= 298, f"Found {len(records)} events in S3; expected the 298 valid events. Run the consumer again?")
    bad = [r for r in records if not {"event_date", "event_hour", "is_checkout"} <= r.keys() or not r.get("user_id")]
    expect(not bad, f"{len(bad)} landed events lack the new features or a user_id; check enrich()")
    expect(all(r["page"] == r["page"].lower() for r in records), "Some landed events still have upper-case page names")
    print(f"{len(records)} cleaned, enriched events landed as GZIP JSON lines in date folders")

else:
    fail(f"unknown step {step!r}")
