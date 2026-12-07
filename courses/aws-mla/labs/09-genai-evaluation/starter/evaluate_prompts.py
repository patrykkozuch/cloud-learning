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
    # TODO 1: overlap = the number of tokens the two share, counting repeats only as often as
    # they appear in both: sum((Counter(cand) & Counter(ref)).values()). precision =
    # overlap / len(cand), recall = overlap / len(ref), F1 = 2PR / (P + R); 0.0 if no overlap.
    return 0.0


def lcs_length(a: list[str], b: list[str]) -> int:
    """Length of the longest common subsequence (dynamic programming, one row at a time)."""
    # TODO 2: the words both lists contain in the same order, not necessarily next to each
    # other: "the cat lay on the mat" and "the cat sat on the mat" share "the cat on the mat",
    # so the LCS length is 5. Keep one row per word of a: row[j] is the LCS length of the words
    # of a seen so far and b[:j]. For each word x of a, build a new row: when x == b[j - 1] it's
    # the previous row's value at j - 1, plus 1; otherwise the larger of the previous row's
    # value at j and the new row's value at j - 1. Return the last value of the last row.
    return 0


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
    # TODO 3: n-gram precision alone rewards very short answers ("64 devices." is all correct
    # words). The brevity penalty fixes that: 1.0 when the candidate has at least as many
    # tokens as the reference, exp(1 - reference_length / candidate_length) when it's shorter,
    # and 0.0 for an empty candidate.
    return 1.0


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
    # TODO 4: the release gate. Add a reason (any text) for:
    #   - each metric in GATED whose candidate mean is more than TOLERANCE below the baseline's,
    #   - each entry in candidate["missing_facts"]: a required fact is missing from an answer,
    #     however good the averages look.
    reasons: list[str] = []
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
    # TODO 5: CI systems such as CodeBuild fail a build when a command exits with a non-zero
    # status. Return 1 when the gate found reasons to block, 0 otherwise.
    return 0


if __name__ == "__main__":
    sys.exit(main())
