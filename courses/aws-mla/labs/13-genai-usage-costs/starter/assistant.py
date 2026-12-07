"""Answer support tickets with Amazon Bedrock and measure what each answer costs.

Each ticket goes through the support-assistant application inference profile. The handbook is a
long, identical system prompt, so it is cached; the tenant travels as request metadata into the
invocation logs. After the run, the token counts and the estimated cost go to CloudWatch.

Usage: python assistant.py
"""

import json
import random
import sys
import time
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

APPLICATION = "support-assistant"
NAMESPACE = "GenAI/Usage"
RETRYABLE = {"ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException", "InternalServerException"}


def build_request(profile_arn: str, handbook: str, question: str, tenant: str) -> dict:
    """The Converse request for one ticket.

    - modelId: the application inference profile, so that usage carries the app's tags
    - system: the handbook text, then a cache point, so that the long prefix every request
      shares is cached
    - messages: one user message with the question
    - inferenceConfig: maxTokens 400 and temperature 0.2
    - requestMetadata: {"application": APPLICATION, "tenant": tenant}, which Bedrock writes to
      the model invocation logs
    """
    # TODO 3: this request calls the AWS-managed profile directly, so no app tag sees its cost,
    # sends the handbook inside every user message, where it can't be cached, and leaves the
    # answer length unlimited. Build the request as the docstring describes; a cache point is
    # the block {"cachePoint": {"type": "default"}}.
    return {
        "modelId": "us.amazon.nova-lite-v1:0",
        "messages": [{"role": "user", "content": [{"text": handbook + "\n\n" + question}]}],
    }


def converse_with_retries(client, request: dict, max_attempts: int = 6, base_delay: float = 0.5,
                          max_delay: float = 8.0) -> tuple[dict, int]:
    """Call client.converse(**request), retrying throttling and transient server errors.

    Retry only errors whose code (error.response["Error"]["Code"]) is in RETRYABLE, and raise
    any other error at once. Before retry n (n = 1, 2, ...), sleep a random time between 0 and
    min(max_delay, base_delay * 2 ** (n - 1)) - "full jitter", so that clients throttled together
    don't all retry at the same moment. After max_attempts calls, raise the last error.
    Return the response and the number of retries it needed.
    """
    # TODO 4: loop over the attempts. Catch ClientError; raise it again when its code isn't in
    # RETRYABLE or when this was the last attempt; otherwise sleep with time.sleep() for
    # random.uniform(0, the capped delay) and try again.
    return client.converse(**request), 0


def request_cost(usage: dict, rates: dict) -> float:
    """The estimated cost in USD of one call, from its usage.

    rates are in USD per 1,000 tokens: input, output, cache_read and cache_write. With prompt
    caching, usage["inputTokens"] counts only the input that was neither read from nor written
    to the cache; cacheReadInputTokens and cacheWriteInputTokens are missing when nothing was
    cached.
    """
    # TODO 5: tokens read from and written to the cache aren't in inputTokens, and they have
    # their own rates. Add them, using .get(..., 0) because the fields can be missing.
    return (usage["inputTokens"] * rates["input"] + usage["outputTokens"] * rates["output"]) / 1000


def find_profile(bedrock) -> str:
    for page in bedrock.get_paginator("list_inference_profiles").paginate(typeEquals="APPLICATION"):
        for profile in page["inferenceProfileSummaries"]:
            if profile["inferenceProfileName"] == APPLICATION:
                return profile["inferenceProfileArn"]
    sys.exit(f"There is no application inference profile named {APPLICATION}. Click Apply first.")


def publish(totals: dict, cloudwatch) -> None:
    dimensions = [{"Name": "Application", "Value": APPLICATION}]
    metrics = [
        ("Requests", totals["requests"], "Count"),
        ("InputTokens", totals["inputTokens"], "Count"),
        ("OutputTokens", totals["outputTokens"], "Count"),
        ("CacheReadInputTokens", totals["cacheReadInputTokens"], "Count"),
        ("CacheWriteInputTokens", totals["cacheWriteInputTokens"], "Count"),
        ("Retries", totals["retries"], "Count"),
        ("EstimatedCost", totals["cost"], "None"),
    ]
    cloudwatch.put_metric_data(Namespace=NAMESPACE, MetricData=[
        {"MetricName": name, "Dimensions": dimensions, "Value": value, "Unit": unit}
        for name, value, unit in metrics
    ])


def main() -> None:
    rates = json.loads(Path("rates.json").read_text())
    handbook = Path("handbook.md").read_text()
    tickets = json.loads(Path("tickets.json").read_text())
    profile_arn = find_profile(boto3.client("bedrock"))
    # One layer owns retries: the SDK makes a single attempt and converse_with_retries decides.
    # SDK retries on top of application retries would multiply the attempts under throttling.
    runtime = boto3.client("bedrock-runtime", config=Config(retries={"mode": "standard", "max_attempts": 1}))

    keys = ["inputTokens", "outputTokens", "cacheReadInputTokens", "cacheWriteInputTokens"]
    totals = {"requests": 0, "retries": 0, "cost": 0.0, **dict.fromkeys(keys, 0)}
    print(f"Model: {profile_arn}")
    for ticket in tickets:
        request = build_request(profile_arn, handbook, ticket["question"], ticket["tenant"])
        response, retries = converse_with_retries(runtime, request)
        usage = response["usage"]
        cost = request_cost(usage, rates)
        totals["requests"] += 1
        totals["retries"] += retries
        totals["cost"] += cost
        for key in keys:
            totals[key] += usage.get(key, 0)
        answer = " ".join(block.get("text", "") for block in response["output"]["message"]["content"])
        print(f"{ticket['id']} {ticket['tenant']:<9}  input {usage['inputTokens']:>5}  "
              f"cache read {usage.get('cacheReadInputTokens', 0):>5}  output {usage['outputTokens']:>4}  "
              f"${cost:.6f}\n    {answer[:110]}")
    publish(totals, boto3.client("cloudwatch"))
    print(f"{totals['requests']} tickets, {totals['retries']} retries, estimated cost ${totals['cost']:.6f}; "
          f"metrics published to {NAMESPACE}")


if __name__ == "__main__":
    main()
