"""Read click events from the stream, clean and enrich them, and deliver them to Firehose.

Run it with the "Run consumer" button, or `python consumer.py`.
"""

from __future__ import annotations

import json
import time
from datetime import datetime

import boto3

STREAM = "clickstream"
DELIVERY_STREAM = "clicks-to-s3"
MAX_BATCH = 500  # PutRecordBatch accepts at most 500 records per call
REQUIRED = ("event_id", "user_id", "page", "ts")


def read_all(client, stream: str) -> list[bytes]:
    """Every record currently in the stream, from the oldest (TRIM_HORIZON), on every shard."""
    data = []
    for shard in client.list_shards(StreamName=stream)["Shards"]:
        iterator = client.get_shard_iterator(
            StreamName=stream, ShardId=shard["ShardId"], ShardIteratorType="TRIM_HORIZON"
        )["ShardIterator"]
        while iterator:
            response = client.get_records(ShardIterator=iterator, Limit=1000)
            data += [record["Data"] for record in response["Records"]]
            if not response["Records"] and response.get("MillisBehindLatest", 0) == 0:
                break
            iterator = response.get("NextShardIterator")
    return data


def enrich(raw: bytes) -> dict | None:
    """Clean one event and add features, or return None to drop it.

    Drop events that aren't valid JSON, lack a required field, or have a timestamp that
    can't be parsed. Lower-case the page name, and add event_date (YYYY-MM-DD), event_hour
    (0-23) and is_checkout (page == "checkout").
    """
    try:
        event = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(event, dict) or any(not event.get(field) for field in REQUIRED):
        return None
    try:
        ts = datetime.fromisoformat(event["ts"])
    except ValueError:
        return None
    page = str(event["page"]).lower()
    return {
        **event,
        "page": page,
        "event_date": ts.date().isoformat(),
        "event_hour": ts.hour,
        "is_checkout": page == "checkout",
    }


def deliver(client, name: str, events: list[dict], max_attempts: int = 5,
            base_delay: float = 0.1) -> int:
    """Send events to Firehose as newline-delimited JSON with PutRecordBatch.

    Use batches of at most 500, resend only the records that failed (FailedPutCount and a
    per-record ErrorCode), with exponential backoff, and return the number delivered.
    """
    records = [{"Data": (json.dumps(e) + "\n").encode()} for e in events]
    delivered = 0
    for start in range(0, len(records), MAX_BATCH):
        pending = records[start:start + MAX_BATCH]
        for attempt in range(max_attempts):
            response = client.put_record_batch(DeliveryStreamName=name, Records=pending)
            failed = [record for record, result in zip(pending, response["RequestResponses"], strict=True)
                      if "ErrorCode" in result]
            delivered += len(pending) - len(failed)
            if not failed:
                break
            pending = failed
            time.sleep(base_delay * 2 ** attempt)
        else:
            raise RuntimeError(f"{len(pending)} records still failed after {max_attempts} attempts")
    return delivered


def main() -> None:
    raw = read_all(boto3.client("kinesis"), STREAM)
    events = [e for e in (enrich(r) for r in raw) if e is not None]
    delivered = deliver(boto3.client("firehose"), DELIVERY_STREAM, events)
    print(f"Read {len(raw)} records, dropped {len(raw) - len(events)}, delivered {delivered} to {DELIVERY_STREAM}")


if __name__ == "__main__":
    main()
