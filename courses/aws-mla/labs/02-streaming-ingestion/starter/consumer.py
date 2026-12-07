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
    # TODO 4: this passes every event through unchanged (and crashes on invalid JSON).
    # Return None for the three kinds of bad events, then return the event with the cleaned
    # page and the three new fields. datetime.fromisoformat() parses the ts values.
    return json.loads(raw)


def deliver(client, name: str, events: list[dict], max_attempts: int = 5,
            base_delay: float = 0.1) -> int:
    """Send events to Firehose as newline-delimited JSON with PutRecordBatch.

    Use batches of at most 500, resend only the records that failed (FailedPutCount and a
    per-record ErrorCode), with exponential backoff, and return the number delivered.
    """
    # TODO 5: end each record with a newline, send batches of at most MAX_BATCH, and resend
    # only failed records (response["RequestResponses"] lists one result per record) with
    # growing waits, like send_with_retries in producer.py.
    records = [{"Data": json.dumps(e).encode()} for e in events]
    client.put_record_batch(DeliveryStreamName=name, Records=records)
    return len(records)


def main() -> None:
    raw = read_all(boto3.client("kinesis"), STREAM)
    events = [e for e in (enrich(r) for r in raw) if e is not None]
    delivered = deliver(boto3.client("firehose"), DELIVERY_STREAM, events)
    print(f"Read {len(raw)} records, dropped {len(raw) - len(events)}, delivered {delivered} to {DELIVERY_STREAM}")


if __name__ == "__main__":
    main()
