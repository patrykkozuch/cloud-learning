"""Checks for the generative AI evaluation lab.

Usage: check.py f1|rouge|bleu|gate|ci
"""

import importlib
import json
import math
import os
import subprocess
import sys
import traceback

from cloudlearn.checks import aws, expect, fail, workspace

BUCKET = "ml-prompt-evals"
PREFIX = "support-assistant"

step = sys.argv[1]


def load():
    os.chdir(workspace())
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("evaluate_prompts")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"evaluate_prompts.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args):
    try:
        return function(*args)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def near(a, b, tolerance=1e-6):
    try:
        return math.isclose(float(a), float(b), abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def check_f1():
    module = load()
    for cand, ref, expected in (
        ("the cat lay on the mat", "the cat sat on the mat", 5 / 6),
        ("Up to 64 devices.", "Up to 64 devices can connect at the same time.", 2 * (4 / 4) * (4 / 10) / (4 / 4 + 4 / 10)),
        ("the the the", "the cat", 2 * (1 / 3) * (1 / 2) / (1 / 3 + 1 / 2)),
        ("completely different", "nothing shared", 0.0),
    ):
        got = call(module.token_f1, cand, ref)
        expect(near(got, expected),
               f"token_f1({cand!r}, {ref!r}) is {got!r}; expected {expected:.4f}. Count a repeated "
               "word only as often as it appears in both (TODO 1)")
    print("token_f1() balances token precision and recall")


def check_rouge():
    module = load()
    for a, b, expected in ((["the", "cat", "lay", "on", "the", "mat"], ["the", "cat", "sat", "on", "the", "mat"], 5),
                           (["a", "b", "c", "d"], ["b", "d", "a", "c"], 2), (["x"], ["y"], 0),
                           (["press", "reset", "for", "10", "seconds"],
                            ["hold", "the", "reset", "button", "for", "10", "seconds"], 4)):
        got = call(module.lcs_length, a, b)
        expect(got == expected, f"lcs_length({a}, {b}) is {got!r}; expected {expected} (TODO 2)")
    got = call(module.rouge_l, "Press reset for 10 seconds", "Hold the reset button for 10 seconds")
    expected = 2 * (4 / 5) * (4 / 7) / (4 / 5 + 4 / 7)
    expect(near(got, expected), f"rouge_l() is {got!r} for the reset example; expected {expected:.4f}")
    print("lcs_length() and rouge_l() measure the longest in-order overlap")


def check_bleu():
    module = load()
    for c, r, expected in ((10, 10, 1.0), (12, 10, 1.0), (5, 10, math.exp(1 - 10 / 5)), (0, 4, 0.0),
                           (9, 10, math.exp(1 - 10 / 9))):
        got = call(module.brevity_penalty, c, r)
        expect(near(got, expected),
               f"brevity_penalty({c}, {r}) is {got!r}; expected {expected:.4f} (TODO 3)")
    short = call(module.bleu, "64 devices.", "Up to 64 devices can connect at the same time.")
    expect(short < 0.1,
           f"BLEU for the two-word answer '64 devices.' is {short:.3f}; the brevity penalty should "
           "push it far below the score of a complete answer (TODO 3)")
    expect(near(call(module.bleu, "the cat sat on the mat", "the cat sat on the mat"), 1.0),
           "BLEU of an answer identical to the reference should be 1.0")
    print("bleu() combines n-gram precision with the brevity penalty")


def results(f1=0.8, rouge=0.8, bleu=0.6, missing=()):
    return {"means": {"exact_match": 0.0, "token_f1": f1, "rouge_l": rouge, "bleu": bleu},
            "missing_facts": [{"id": i, "fact": f} for i, f in missing]}


def check_gate():
    module = load()
    base = results()
    expect(call(module.gate, base, results(0.79, 0.81, 0.59)) == [],
           "Drops within the tolerance (0.02) must not block the candidate (TODO 4)")
    reasons = call(module.gate, base, results(0.75, 0.8, 0.6))
    expect(isinstance(reasons, list) and len(reasons) == 1,
           f"token_f1 dropping from 0.80 to 0.75 should give one reason to block; got {reasons!r} (TODO 4)")
    reasons = call(module.gate, base, results(0.9, 0.9, 0.9, missing=[("g01", "2 year")]))
    expect(len(reasons) == 1,
           f"A missing required fact must block the candidate even when every average improved; "
           f"got {reasons!r} (TODO 4)")
    reasons = call(module.gate, base, results(0.7, 0.7, 0.5, missing=[("g01", "2 year"), ("g05", "64")]))
    expect(len(reasons) == 5, f"Expected 5 reasons (3 metrics, 2 facts); got {len(reasons)} (TODO 4)")
    print("gate() blocks metric drops beyond the tolerance and any missing required fact")


def check_ci():
    module = load()
    codes = {}
    for version in ("v2", "v3"):
        run = subprocess.run([sys.executable, "evaluate_prompts.py", "--candidate", version],
                             cwd=workspace(), capture_output=True, text=True, timeout=120)
        expect("Traceback" not in run.stderr, f"The run for {version} failed:\n{run.stderr[-800:]}")
        codes[version] = run.returncode
    expect(codes["v2"] == 1,
           f"v2 misses a required fact, so the script must exit with status 1 to fail the build; "
           f"it exited with {codes['v2']} (TODOs 4 and 5)")
    expect(codes["v3"] == 0, f"v3 passes the gate, so the script must exit with 0; got {codes['v3']}")

    s3 = aws("s3")
    golden = module.read_jsonl("golden_set.jsonl")
    for version, decision in (("v2", "block"), ("v3", "promote")):
        try:
            report = json.loads(s3.get_object(Bucket=BUCKET, Key=f"{PREFIX}/{version}.json")["Body"].read())
        except Exception:  # noqa: BLE001
            fail(f"s3://{BUCKET}/{PREFIX}/{version}.json not found")
        expect(report.get("decision") == decision,
               f"The report for {version} says {report.get('decision')!r}; expected {decision!r}")
        outputs = {r["id"]: r["output"] for r in module.read_jsonl(f"outputs/{version}.jsonl")}
        means = report["results"][version]["means"]
        rouge = sum(module.rouge_l(outputs[i["id"]], i["reference"]) for i in golden) / len(golden)
        expect(near(means.get("rouge_l"), rouge) and means.get("rouge_l", 0) > 0.5,
               f"The report's rouge_l for {version} is {means.get('rouge_l')!r}; expected about {rouge:.3f}")
    print("v2 is blocked (a missing warranty fact, despite better averages) with exit status 1; "
          "v3 is promoted; both reports are in S3")


{"f1": check_f1, "rouge": check_rouge, "bleu": check_bleu, "gate": check_gate, "ci": check_ci}[step]()
