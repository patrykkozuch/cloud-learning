"""Send synthetic click events to the clickstream Kinesis data stream.

Run it with the "Run producer" button, or `python producer.py`.
"""

from __future__ import annotations

import json
import random
import time
from datetime import UTC, datetime, timedelta

import boto3

STREAM = "clickstream"
MAX_BATCH = 500  # PutRecords accepts at most 500 records per call
PAGES = ["home", "search", "product", "cart", "checkout"]


def make_events(count: int, seed: int = 7) -> list[dict]:
    """Synthetic click events. A few are deliberately broken for the consumer to drop."""
    rng = random.Random(seed)
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    events = []
    for i in range(count):
        page = rng.choice(PAGES)
        events.append({
            "event_id": f"e{i:05d}",
            "user_id": f"u{rng.randint(1, 50):03d}",
            "page": page.upper() if i % 10 == 0 else page,  # inconsistent casing to clean up
            "ts": (start + timedelta(seconds=7 * i)).isoformat(),
            "price": round(rng.uniform(5, 300), 2) if page in ("product", "checkout") else None,
        })
    events[13].pop("user_id")  # missing a required field
    events[42]["ts"] = "not-a-time"  # unparseable timestamp
    return events


def to_entries(events: list[dict]) -> list[dict]:
    """PutRecords entries. Partitioning by user keeps each user's events in order."""
    return [{"Data": json.dumps(e).encode(), "PartitionKey": e.get("user_id", "unknown")} for e in events]


def send_with_retries(client, stream: str, entries: list[dict], max_attempts: int = 5,
                      base_delay: float = 0.1) -> int:
    """Write entries with PutRecords in batches of at most 500.

    PutRecords can succeed partially: throttled records come back with an ErrorCode while the
    others are stored. Resend only the failed entries, waiting longer after each attempt
    (exponential backoff). Return the number of records written; raise RuntimeError if some
    records still fail after max_attempts.
    """
    written = 0
    for start in range(0, len(entries), MAX_BATCH):
        pending = entries[start:start + MAX_BATCH]
        for attempt in range(max_attempts):
            response = client.put_records(StreamName=stream, Records=pending)
            failed = [entry for entry, result in zip(pending, response["Records"], strict=True)
                      if "ErrorCode" in result]
            written += len(pending) - len(failed)
            if not failed:
                break
            pending = failed
            time.sleep(base_delay * 2 ** attempt)
        else:
            raise RuntimeError(f"{len(pending)} records still failed after {max_attempts} attempts")
    return written


def main() -> None:
    events = make_events(300)
    written = send_with_retries(boto3.client("kinesis"), STREAM, to_entries(events))
    print(f"Wrote {written} click events to {STREAM}")


if __name__ == "__main__":
    main()
