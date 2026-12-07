"""Checks for the bias and class imbalance lab.

Usage: check.py metrics|cdd|split|oversample|output
"""

import copy
import csv
import importlib
import io
import json
import math
import os
import sys
import traceback
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

BUCKET = "ml-bias-reports"
PREFIX = "loans"

step = sys.argv[1]


def load():
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("analyze")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"analyze.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args):
    try:
        return function(*args)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def close(a, b, tolerance=1e-9) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def make(count, gender, product, approved, start=0):
    return [{"application_id": f"X{start + i:05d}", "gender": gender, "product": product,
             "income_k": "50.0", "credit_score": "650", "approved": approved}
            for i in range(count)]


# --------------------------------------------------------------------------- reference


def ref_metrics(rows):
    d = [r for r in rows if r["gender"] == "female"]
    a = [r for r in rows if r["gender"] != "female"]
    q_a = sum(r["approved"] for r in a) / len(a)
    q_d = sum(r["approved"] for r in d) / len(d)
    return {"CI": (len(a) - len(d)) / len(rows), "DPL": q_a - q_d}


def ref_dd(rows):
    def share(group):
        return sum(r["gender"] == "female" for r in group) / len(group) if group else 0.0

    return share([r for r in rows if r["approved"] == 0]) - share([r for r in rows if r["approved"] == 1])


def ref_cdd(rows):
    groups = {}
    for r in rows:
        groups.setdefault(r["product"], []).append(r)
    return sum(len(g) * ref_dd(g) for g in groups.values()) / len(rows)


def dataset():
    path = Path(os.environ.get("LAB_DIR", ".")) / "starter" / "applications.csv"
    if not path.is_file():
        path = workspace() / "applications.csv"
    with path.open(newline="", encoding="utf-8") as f:
        return [dict(r, approved=int(r["approved"])) for r in csv.DictReader(f)]


# --------------------------------------------------------------------------- checks


def check_metrics():
    module = load()
    # The lesson's example: 9,000 vs 1,000 rows; 60% vs 30% approved.
    rows = (make(5400, "male", "auto", 1) + make(3600, "male", "auto", 0, 5400)
            + make(300, "female", "auto", 1, 9000) + make(700, "female", "auto", 0, 9300))
    result = call(module.bias_metrics, rows)
    expect(isinstance(result, dict) and "CI" in result and "DPL" in result,
           'bias_metrics() should return {"CI": ..., "DPL": ...}')
    expect(close(result["CI"], 0.8),
           f"With 9,000 men and 1,000 women, CI should be (9000 - 1000) / 10000 = 0.8; got "
           f"{result['CI']!r} (TODO 1)")
    expect(close(result["DPL"], 0.3),
           f"With 60% of men and 30% of women approved, DPL should be 0.6 - 0.3 = 0.3; got "
           f"{result['DPL']!r} (TODO 1)")
    balanced = make(50, "male", "auto", 1) + make(50, "female", "auto", 1, 50)
    result = call(module.bias_metrics, balanced)
    expect(close(result["CI"], 0.0) and close(result["DPL"], 0.0),
           f"Equal facets with equal approval rates should give CI 0 and DPL 0; got {result}")
    print("bias_metrics() computes CI and DPL with the Clarify formulas")


def simpson():
    """Women apply mostly for personal loans, which are approved less often for everyone."""
    rows, start = [], 0
    for gender, product, approved, count in [
        ("female", "personal", 1, 7), ("female", "personal", 0, 93),
        ("female", "mortgage", 1, 9), ("female", "mortgage", 0, 21),
        ("male", "personal", 1, 4), ("male", "personal", 0, 46),
        ("male", "mortgage", 1, 60), ("male", "mortgage", 0, 120),
    ]:
        rows += make(count, gender, product, approved, start)
        start += count
    return rows


def check_cdd():
    module = load()
    rows = simpson()
    dd = call(module.demographic_disparity, copy.deepcopy(rows))
    expect(close(dd, ref_dd(rows)),
           f"demographic_disparity() should be {ref_dd(rows):.4f} for the test data (women are "
           f"{ref_dd(rows):.1%} more of the rejections than of the approvals); got {dd!r} (TODO 2a)")
    empty = call(module.demographic_disparity, make(10, "female", "auto", 1))
    expect(close(empty, -1.0),
           f"When every row is approved, the share among rejections counts as 0, so DD is 0 - 1 = -1; "
           f"got {empty!r} (TODO 2a)")
    value = call(module.cdd, copy.deepcopy(rows))
    expect(close(value, ref_cdd(rows)),
           f"cdd() should be {ref_cdd(rows):.4f}: inside each product the approval rates are almost "
           f"equal, so most of the disparity disappears once you condition on product; got {value!r} (TODO 2b)")
    print(f"Overall DD is {ref_dd(rows):.3f} but CDD by product is {ref_cdd(rows):.3f}: "
          "Simpson's paradox detected correctly")


def check_split():
    module = load()
    # Sorted by date, with all approvals at the end: a positional split would be badly skewed.
    rows = make(900, "male", "auto", 0) + make(100, "female", "auto", 1, 900)
    result = call(module.stratified_split, copy.deepcopy(rows))
    expect(isinstance(result, tuple | list) and len(result) == 3,
           "stratified_split() should return (train, validation, test)")
    train, validation, test = result
    ids = [r["application_id"] for split in result for r in split]
    expect(len(ids) == len(rows) and len(set(ids)) == len(rows),
           f"The three splits should hold each of the {len(rows)} rows exactly once; they hold "
           f"{len(ids)} rows, {len(set(ids))} distinct (TODO 3)")
    for name, split, size in (("train", train, 700), ("validation", validation, 150),
                              ("test", test, 150)):
        positives = sum(r["approved"] for r in split)
        expect(abs(len(split) - size) <= 2,
               f"{name} has {len(split)} rows; expected about {size} (70/15/15) (TODO 3)")
        expect(abs(positives - size // 10) <= 1,
               f"{name} has {positives} approved rows out of {len(split)}; a stratified split keeps "
               f"the overall 10% in every split, so expected about {size // 10} (TODO 3)")
    print("stratified_split() keeps the 10% approval rate in train, validation and test")


def check_oversample():
    module = load()
    rows = make(80, "male", "auto", 0) + make(20, "female", "auto", 1, 80)
    original = copy.deepcopy(rows)
    result = call(module.oversample, rows)
    expect(rows == original, "oversample() changed the list it was given; return a new list")
    positives = [r for r in result if r["approved"] == 1]
    negatives = [r for r in result if r["approved"] == 0]
    expect(len(negatives) == 80,
           f"oversample() should keep all 80 negative rows and add none; got {len(negatives)} (TODO 4a)")
    expect(len(positives) == 80,
           f"With 80 negatives, oversampling should end with 80 positives (20 originals and 60 "
           f"copies); got {len(positives)} (TODO 4a)")
    original_ids = {r["application_id"] for r in original if r["approved"] == 1}
    expect(original_ids <= {r["application_id"] for r in positives},
           "Keep every original positive row, then add copies (TODO 4a)")
    expect({r["application_id"] for r in positives} <= original_ids,
           "The added rows should be copies of existing positive rows (TODO 4a)")
    weight = call(module.scale_pos_weight, original)
    expect(close(weight, 4.0),
           f"scale_pos_weight() should be negatives / positives = 80 / 20 = 4.0; got {weight!r} (TODO 4b)")
    print("oversample() balances the classes with copies of positive rows; scale_pos_weight() is 4.0")


def read_csv(s3, key):
    try:
        text = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode()
    except s3.exceptions.NoSuchKey:
        fail(f"s3://{BUCKET}/{key} not found. Click **Run analysis**.")
    return [dict(r, approved=int(r["approved"])) for r in csv.DictReader(io.StringIO(text))]


def check_output():
    s3 = aws("s3")
    names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
    expect(BUCKET in names, f"Bucket {BUCKET} not found. Click **Run analysis**.")
    try:
        report = json.loads(s3.get_object(Bucket=BUCKET, Key=f"{PREFIX}/report.json")["Body"].read())
    except s3.exceptions.NoSuchKey:
        fail(f"s3://{BUCKET}/{PREFIX}/report.json not found. Click **Run analysis**.")

    rows = dataset()
    expected = {**ref_metrics(rows), "DD": ref_dd(rows), "CDD": ref_cdd(rows)}
    bias = report.get("pre_training_bias", {})
    for key, value in expected.items():
        expect(close(bias.get(key), value, 1e-6),
               f"report.json has {key} = {bias.get(key)!r}; expected {value:.4f} for the full "
               "dataset (TODOs 1 and 2), then run the analysis again")

    train = read_csv(s3, f"{PREFIX}/train.csv")
    validation = read_csv(s3, f"{PREFIX}/validation.csv")
    test = read_csv(s3, f"{PREFIX}/test.csv")
    rate = sum(r["approved"] for r in rows) / len(rows)
    held_out = {r["application_id"] for r in validation + test}
    leaked = held_out & {r["application_id"] for r in train}
    expect(not leaked,
           f"{len(leaked)} applications are in training and in validation or test. Oversampling "
           "before the split copies rows across splits: split first, then oversample only the "
           "training split (TODO 5)")
    for name, split in (("validation", validation), ("test", test)):
        split_rate = sum(r["approved"] for r in split) / len(split)
        expect(abs(split_rate - rate) < 0.01,
               f"{name} is {split_rate:.1%} approved, but the real rate is {rate:.1%}. Validation "
               "and test must keep the real class mix (TODOs 3 and 5)")
    expect(len(train) + len(set(held_out)) > 0.99 * len(rows),
           "Some applications are missing from the splits")
    positives = sum(r["approved"] for r in train)
    expect(positives == len(train) - positives,
           f"train.csv has {positives} approved and {len(train) - positives} rejected rows; "
           "oversample the training split until they match (TODO 4a)")
    original_train = {r["application_id"] for r in train}
    unbalanced = [r for r in rows if r["application_id"] in original_train]
    weight = report.get("class_balance", {}).get("scale_pos_weight")
    pos = sum(r["approved"] for r in unbalanced)
    expect(close(weight, (len(unbalanced) - pos) / pos, 1e-6),
           f"scale_pos_weight is {weight!r}; compute it on the training split before oversampling: "
           f"{len(unbalanced) - pos} / {pos} = {(len(unbalanced) - pos) / pos:.3f} (TODOs 4b and 5)")
    print(f"Bias report (CI {expected['CI']:.3f}, DPL {expected['DPL']:.3f}, DD {expected['DD']:.3f}, "
          f"CDD {expected['CDD']:.3f}) and leak-free splits are in s3://{BUCKET}/{PREFIX}/; only "
          f"training is balanced, validation and test keep the real {rate:.1%} approval rate")


{"metrics": check_metrics, "cdd": check_cdd, "split": check_split, "oversample": check_oversample,
 "output": check_output}[step]()
