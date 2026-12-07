"""Write three days of captured traffic for the churn endpoint to S3.

The emulator can't host a real SageMaker AI endpoint, so this script writes what endpoint data
capture would have written: JSON Lines files partitioned by endpoint, variant, day and hour, one
record per request with the request body, the model's response and the event metadata.

- 2026-12-01: a normal day.
- 2026-12-02: a student campaign starts; 40% of requests come from young, new customers.
- 2026-12-03: the campaign continues, and mobile app 5.2 ships a bug: its requests (35%) leave
  out tenure_months and send support_calls as text.

The random generator is seeded, so every run writes the same files to the same keys.

Usage: python simulate_traffic.py
"""

import json
import math
import random
import uuid

import boto3

BUCKET = "churn-monitoring"
CAPTURE_PREFIX = "datacapture/churn-endpoint/AllTraffic"
DAYS = ["2026-12-01", "2026-12-02", "2026-12-03"]
HOURS = [2, 6, 10, 14, 18, 22]
REQUESTS_PER_HOUR = 60
CAMPAIGN_SHARE = 0.4
BUGGY_APP_SHARE = 0.35


def pick(rng: random.Random, options: list[tuple[str, float]]) -> str:
    u, total = rng.random(), 0.0
    for value, share in options:
        total += share
        if u < total:
            return value
    return options[-1][0]


def poisson(rng: random.Random, mean: float) -> int:
    """Knuth's method, using only rng.random() so every Python version draws the same numbers."""
    limit, count, product = math.exp(-mean), 0, rng.random()
    while product > limit:
        count += 1
        product *= rng.random()
    return count


def existing_customer(rng: random.Random) -> dict:
    return {
        "age": min(85, max(18, round(rng.gauss(44, 12)))),
        "tenure_months": min(120, int(-30 * math.log(1 - rng.random()))),
        "monthly_spend": round(math.exp(rng.gauss(3.9, 0.35)), 2),
        "support_calls": poisson(rng, 1.2),
        "plan": pick(rng, [("basic", 0.2), ("standard", 0.55), ("premium", 0.25)]),
    }


def campaign_customer(rng: random.Random) -> dict:
    """Students who joined through the December campaign: young, new, mostly on the basic plan."""
    return {
        "age": min(85, max(18, round(rng.gauss(23, 3)))),
        "tenure_months": int(-1.5 * math.log(1 - rng.random())),
        "monthly_spend": round(math.exp(rng.gauss(3.9, 0.35)), 2),
        "support_calls": poisson(rng, 1.2),
        "plan": pick(rng, [("basic", 0.7), ("standard", 0.25), ("premium", 0.05)]),
    }


def churn_probability(request: dict) -> float:
    """The model's answer. The endpoint's preprocessing fills a missing tenure with 0."""
    tenure = request.get("tenure_months") or 0
    z = (-1.0 + 0.35 * float(request["support_calls"]) - 0.04 * tenure
         + 0.6 * (request["plan"] == "basic") - 0.01 * (request["monthly_spend"] - 50))
    return round(1 / (1 + math.exp(-z)), 4)


def request_for(rng: random.Random, day: str) -> dict:
    campaign = day >= "2026-12-02" and rng.random() < CAMPAIGN_SHARE
    request = campaign_customer(rng) if campaign else existing_customer(rng)
    if day >= "2026-12-03" and rng.random() < BUGGY_APP_SHARE:
        del request["tenure_months"]
        request["support_calls"] = str(request["support_calls"])
    return request


def capture_record(rng: random.Random, day: str, hour: int, number: int) -> dict:
    request = request_for(rng, day)
    second = number * 3600 // REQUESTS_PER_HOUR + int(rng.random() * 3600 / REQUESTS_PER_HOUR)
    return {
        "captureData": {
            "endpointInput": {
                "observedContentType": "application/json",
                "mode": "INPUT",
                "data": json.dumps(request),
                "encoding": "JSON",
            },
            "endpointOutput": {
                "observedContentType": "application/json",
                "mode": "OUTPUT",
                "data": json.dumps({"churn_probability": churn_probability(request)}),
                "encoding": "JSON",
            },
        },
        "eventMetadata": {
            "eventId": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
            "inferenceId": f"req-{day.replace('-', '')}-{hour:02d}{number:03d}",
            "inferenceTime": f"{day}T{hour:02d}:{second // 60:02d}:{second % 60:02d}Z",
        },
        "eventVersion": "0",
    }


def main() -> None:
    s3 = boto3.client("s3")
    rng = random.Random(1202)
    for day in DAYS:
        for hour in HOURS:
            records = [capture_record(rng, day, hour, n) for n in range(REQUESTS_PER_HOUR)]
            name = uuid.UUID(int=rng.getrandbits(128), version=4)
            key = f"{CAPTURE_PREFIX}/{day.replace('-', '/')}/{hour:02d}/{name}.jsonl"
            body = "".join(json.dumps(record) + "\n" for record in records)
            s3.put_object(Bucket=BUCKET, Key=key, Body=body.encode(), ContentType="application/jsonl")
        print(f"{day}: {len(HOURS)} files, {len(HOURS) * REQUESTS_PER_HOUR} requests")
    print(f"Captured traffic is in s3://{BUCKET}/{CAPTURE_PREFIX}/")


if __name__ == "__main__":
    main()
