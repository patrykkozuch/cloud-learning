"""Compare a candidate prompt version with the current one on the golden set, and gate it.

Usage: python evaluate_prompts.py --candidate v2 [--baseline v1]

Scores the saved outputs of both versions with reference-based metrics, checks that every
required fact is present, writes a report to S3 and exits with status 1 if the candidate must
be blocked, so a CI build that runs this script fails.
"""

import argparse
import json
import math
import re
import sys
from collections import Counter

import boto3

BUCKET = "ml-prompt-evals"
PREFIX = "support-assistant"
METRICS = ("exact_match", "token_f1", "rouge_l", "bleu")
GATED = ("token_f1", "rouge_l", "bleu")  # a drop of more than TOLERANCE blocks the release
TOLERANCE = 0.02


def tokens(text: str) -> list[str]:
    """Lower-case words and numbers, without punctuation ("2-year" -> ["2", "year"])."""
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower())


def exact_match(candidate: str, reference: str) -> float:
    return 1.0 if tokens(candidate) == tokens(reference) else 0.0


def token_f1(candidate: str, reference: str) -> float:
    """The harmonic mean of token precision and recall, counting repeated words."""
    cand, ref = tokens(candidate), tokens(reference)
    overlap = sum((Counter(cand) & Counter(ref)).values())
    if overlap == 0:
        return 0.0
    precision, recall = overlap / len(cand), overlap / len(ref)
    return 2 * precision * recall / (precision + recall)


def lcs_length(a: list[str], b: list[str]) -> int:
    """Length of the longest common subsequence (dynamic programming, one row at a time)."""
    previous = [0] * (len(b) + 1)
    for x in a:
        current = [0]
        for j, y in enumerate(b, start=1):
            current.append(previous[j - 1] + 1 if x == y else max(previous[j], current[j - 1]))
        previous = current
    return previous[-1]


def rouge_l(candidate: str, reference: str) -> float:
    """ROUGE-L F1: precision and recall of the longest common subsequence."""
    cand, ref = tokens(candidate), tokens(reference)
    lcs = lcs_length(cand, ref)
    if lcs == 0:
        return 0.0
    precision, recall = lcs / len(cand), lcs / len(ref)
    return 2 * precision * recall / (precision + recall)


def ngram_precision(cand: list[str], ref: list[str], n: int) -> float:
    """Clipped n-gram precision; add-one smoothing for n > 1 so one missing n-gram isn't fatal."""
    cand_ngrams = Counter(tuple(cand[i:i + n]) for i in range(len(cand) - n + 1))
    ref_ngrams = Counter(tuple(ref[i:i + n]) for i in range(len(ref) - n + 1))
    matches = sum((cand_ngrams & ref_ngrams).values())
    total = sum(cand_ngrams.values())
    if n == 1:
        return matches / total if total else 0.0
    return (matches + 1) / (total + 1)


def brevity_penalty(candidate_length: int, reference_length: int) -> float:
    """1 for candidates at least as long as the reference, exp(1 - r / c) for shorter ones."""
    if candidate_length == 0:
        return 0.0
    if candidate_length >= reference_length:
        return 1.0
    return math.exp(1 - reference_length / candidate_length)


def bleu(candidate: str, reference: str) -> float:
    """Sentence BLEU-4: geometric mean of 1- to 4-gram precisions times the brevity penalty."""
    cand, ref = tokens(candidate), tokens(reference)
    precisions = [ngram_precision(cand, ref, n) for n in range(1, 5)]
    if min(precisions) == 0:
        return 0.0
    geometric_mean = math.exp(sum(math.log(p) for p in precisions) / 4)
    return brevity_penalty(len(cand), len(ref)) * geometric_mean


def missing_facts(output: str, facts: list[str]) -> list[str]:
    """Required facts that don't appear in the output (compared as token sequences)."""
    text = " " + " ".join(tokens(output)) + " "
    return [fact for fact in facts if " " + " ".join(tokens(fact)) + " " not in text]


def score(golden: list[dict], outputs: dict[str, str]) -> dict:
    """Mean of each metric over the golden set, plus the required facts each output misses."""
    totals = dict.fromkeys(METRICS, 0.0)
    missing = []
    for item in golden:
        output, reference = outputs.get(item["id"], ""), item["reference"]
        totals["exact_match"] += exact_match(output, reference)
        totals["token_f1"] += token_f1(output, reference)
        totals["rouge_l"] += rouge_l(output, reference)
        totals["bleu"] += bleu(output, reference)
        missing += [{"id": item["id"], "fact": f} for f in missing_facts(output, item["must_include"])]
    return {"means": {m: totals[m] / len(golden) for m in METRICS}, "missing_facts": missing}


def gate(baseline: dict, candidate: dict) -> list[str]:
    """Reasons to block the candidate; an empty list means it can be promoted."""
    reasons = []
    for metric in GATED:
        drop = baseline["means"][metric] - candidate["means"][metric]
        if drop > TOLERANCE:
            reasons.append(f"{metric} dropped by {drop:.3f}, more than the tolerance {TOLERANCE}")
    for miss in candidate["missing_facts"]:
        reasons.append(f"{miss['id']} is missing the required fact {miss['fact']!r}")
    return reasons


def read_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--baseline", default="v1")
    args = parser.parse_args(argv)

    golden = read_jsonl("golden_set.jsonl")
    results = {}
    for version in (args.baseline, args.candidate):
        outputs = {row["id"]: row["output"] for row in read_jsonl(f"outputs/{version}.jsonl")}
        results[version] = score(golden, outputs)

    reasons = gate(results[args.baseline], results[args.candidate])
    decision = "block" if reasons else "promote"
    report = {"baseline": args.baseline, "candidate": args.candidate, "tolerance": TOLERANCE,
              "results": results, "decision": decision, "reasons": reasons}

    s3 = boto3.client("s3")
    if BUCKET not in [b["Name"] for b in s3.list_buckets().get("Buckets", [])]:
        s3.create_bucket(Bucket=BUCKET)
    s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}/{args.candidate}.json",
                  Body=json.dumps(report, indent=2).encode(), ContentType="application/json")

    print(f"{'metric':<12}{args.baseline:>8}{args.candidate:>8}")
    for metric in METRICS:
        print(f"{metric:<12}{results[args.baseline]['means'][metric]:>8.3f}"
              f"{results[args.candidate]['means'][metric]:>8.3f}")
    print(f"Decision for {args.candidate}: {decision.upper()}")
    for reason in reasons:
        print(f"  - {reason}")
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
