"""Estimate one day of model cost per tenant from Amazon Bedrock model invocation logs.

invocation-logs.jsonl holds one day of the account's invocation log records, reduced to the
fields this report needs. Full records also carry the request and response bodies.

Usage: python tenant_report.py
"""

import json
from pathlib import Path

APPLICATION_PROFILE = ":application-inference-profile/"


def tenant_costs(records: list[dict], rates: dict) -> dict[str, dict]:
    """Calls, tokens and estimated cost per tenant.

    The tenant is record["requestMetadata"]["tenant"]. Records without request metadata, or
    without a tenant in it, count as "untagged". The tokens are record["input"]["inputTokenCount"]
    and record["output"]["outputTokenCount"], priced at rates["input"] and rates["output"]
    (USD per 1,000 tokens).
    Return {tenant: {"calls": int, "input_tokens": int, "output_tokens": int, "cost": float}}.
    """
    result: dict[str, dict] = {}
    for record in records:
        tenant = record.get("requestMetadata", {}).get("tenant", "untagged")
        row = result.setdefault(tenant, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0})
        tokens_in, tokens_out = record["input"]["inputTokenCount"], record["output"]["outputTokenCount"]
        row["calls"] += 1
        row["input_tokens"] += tokens_in
        row["output_tokens"] += tokens_out
        row["cost"] += (tokens_in * rates["input"] + tokens_out * rates["output"]) / 1000
    return result


def main() -> None:
    rates = json.loads(Path("rates.json").read_text())
    lines = Path("invocation-logs.jsonl").read_text().splitlines()
    records = [json.loads(line) for line in lines if line.strip()]
    costs = tenant_costs(records, rates)
    total = sum(row["cost"] for row in costs.values())
    days = sorted({record["timestamp"][:10] for record in records})
    print(f"{len(records)} model calls on {', '.join(days)}, estimated cost ${total:.4f}")
    print(f"{'tenant':<10} {'calls':>5} {'input tokens':>13} {'output tokens':>14} {'cost':>9} {'share':>6}")
    for tenant, row in sorted(costs.items(), key=lambda item: item[1]["cost"], reverse=True):
        share = row["cost"] / total if total else 0.0
        cost = f"${row['cost']:.4f}"
        print(f"{tenant:<10} {row['calls']:>5} {row['input_tokens']:>13,} {row['output_tokens']:>14,} "
              f"{cost:>9} {share:>6.0%}")

    bypassed = [record for record in records if APPLICATION_PROFILE not in record["modelId"]]
    if bypassed:
        callers = sorted({record["identity"]["arn"].split("/")[1] for record in bypassed})
        print(f"{len(bypassed)} calls didn't go through an application inference profile, so no app "
              f"tag carries their cost to Cost Explorer or the budget. Callers: {', '.join(callers)}")


if __name__ == "__main__":
    main()
