"""Review what the guardrail did in a set of Converse responses, and keep a log that is safe to share.

sample-responses.jsonl holds sample responses in the format Amazon Bedrock returns with the trace
enabled: answered, masked and blocked ones. The emulator doesn't evaluate guardrails, so these
samples stand in for a day of production traffic.

Usage: python review.py
"""

import json
from collections import Counter
from pathlib import Path

from assistant import summarize


def main() -> None:
    records = [json.loads(line) for line in Path("sample-responses.jsonl").read_text().splitlines() if line.strip()]
    log, outcomes, policies = [], Counter(), Counter()
    print(f"{'response':<22} {'outcome':<9} {'stage':<7} policies")
    for record in records:
        summary = summarize(record["response"])
        log.append({"id": record["id"], **summary})
        outcomes[summary["outcome"]] += 1
        policies.update(summary["policies"])
        print(f"{record['id']:<22} {summary['outcome']:<9} {summary['stage'] or '-':<7} "
              f"{', '.join(summary['policies']) or '-'}")
    Path("guardrail-log.jsonl").write_text("".join(json.dumps(entry) + "\n" for entry in log))
    print("\n" + ", ".join(f"{count} {outcome}" for outcome, count in sorted(outcomes.items())))
    for policy, count in policies.most_common():
        print(f"  {count} x {policy}")
    print("Summaries written to guardrail-log.jsonl")


if __name__ == "__main__":
    main()
