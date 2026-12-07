"""Checks for the classifier evaluation lab.

Usage: check.py confusion|metrics|auc|threshold|report
"""

import datetime
import importlib
import json
import math
import os
import sys
import traceback

from cloudlearn.checks import aws, expect, fail, workspace

BUCKET = "ml-model-evaluation"
REPORT_KEY = "fraud/v3/evaluation.json"
NAMESPACE = "MLModels/FraudDetector"

step = sys.argv[1]


def load():
    os.chdir(workspace())
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("evaluate")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"evaluate.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args):
    try:
        return function(*args)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def close(a, b, tolerance=1e-9):
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


# --------------------------------------------------------------------------- reference


def ref_cm(labels, scores, threshold):
    cm = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    for y, s in zip(labels, scores, strict=True):
        key = ("tp" if y else "fp") if s >= threshold else ("fn" if y else "tn")
        cm[key] += 1
    return cm


def ref_metrics(cm):
    def ratio(a, b):
        return a / b if b else 0.0

    p, r = ratio(cm["tp"], cm["tp"] + cm["fp"]), ratio(cm["tp"], cm["tp"] + cm["fn"])
    return {"accuracy": ratio(cm["tp"] + cm["tn"], sum(cm.values())), "precision": p, "recall": r,
            "specificity": ratio(cm["tn"], cm["tn"] + cm["fp"]), "f1": ratio(2 * p * r, p + r)}


def ref_auc(labels, scores):
    pos = [s for s, y in zip(scores, labels, strict=True) if y]
    neg = [s for s, y in zip(scores, labels, strict=True) if not y]
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def ref_threshold(labels, scores, cost_fp, cost_fn):
    best = None
    for t in sorted(set(scores), reverse=True):
        cm = ref_cm(labels, scores, t)
        cost = cost_fp * cm["fp"] + cost_fn * cm["fn"]
        if best is None or cost < best[1]:
            best = (t, cost)
    return best[0]


# --------------------------------------------------------------------------- checks

LABELS = [1, 1, 1, 0, 0, 0, 0, 0, 1, 0]
SCORES = [0.9, 0.7, 0.4, 0.8, 0.3, 0.2, 0.1, 0.7, 0.2, 0.05]


def check_confusion():
    module = load()
    for threshold in (0.5, 0.7, 0.0, 1.5):
        got = call(module.confusion_matrix, LABELS, SCORES, threshold)
        expected = ref_cm(LABELS, SCORES, threshold)
        expect(got == expected,
               f"confusion_matrix(threshold={threshold}) returned {got}; expected {expected}. A "
               "score equal to the threshold counts as fraud (TODO 1)")
    print("confusion_matrix() counts TP, FP, TN and FN; a score at the threshold is flagged")


def check_metrics():
    module = load()
    cases = [{"tp": 80, "fp": 20, "tn": 880, "fn": 20}, {"tp": 0, "fp": 0, "tn": 95, "fn": 5},
             {"tp": 5, "fp": 95, "tn": 0, "fn": 0}]
    for cm in cases:
        got = call(module.classification_metrics, dict(cm))
        for name, value in ref_metrics(cm).items():
            expect(close(got.get(name), value, 1e-9),
                   f"For {cm}, {name} is {got.get(name)!r}; expected {value:.4f}. Empty "
                   "denominators give 0 (TODO 2)")
    print("classification_metrics() computes accuracy, precision, recall, specificity and F1")


def check_auc():
    module = load()
    cases = [(LABELS, SCORES), ([1, 0, 1, 0], [0.5, 0.5, 0.5, 0.5]), ([1, 1, 0, 0], [0.9, 0.8, 0.2, 0.1]),
             ([1, 0, 0, 1, 0], [0.2, 0.9, 0.8, 0.3, 0.1])]
    for labels, scores in cases:
        got = call(module.roc_auc, labels, scores)
        expected = ref_auc(labels, scores)
        expect(close(got, expected, 1e-9),
               f"roc_auc({labels}, {scores}) is {got!r}; expected {expected:.4f}. Count pairs of "
               "one positive and one negative: higher positive score 1, tie 0.5 (TODO 3)")
    print("roc_auc() is the share of fraud and legitimate pairs ranked correctly, ties counting half")


def check_threshold():
    module = load()
    labels = [1, 0, 1, 0, 0, 1, 0, 0, 0, 0]
    scores = [0.95, 0.9, 0.6, 0.55, 0.5, 0.45, 0.3, 0.2, 0.1, 0.05]
    expected = ref_threshold(labels, scores, module.COST_FALSE_POSITIVE, module.COST_FALSE_NEGATIVE)
    got = call(module.choose_threshold, labels, scores)
    expect(close(got, expected),
           f"choose_threshold() picked {got!r} for the test data; the cheapest threshold is "
           f"{expected} (TODO 4a)")
    # 0.99 misses one fraud (400); 0.4 catches it but flags 80 legitimate payments (80 x 5 = 400).
    tie_labels = [1] + [0] * 80 + [1]
    tie_scores = [0.99] + [round(0.5 + i * 0.005, 3) for i in range(80)] + [0.4]
    got = call(module.choose_threshold, tie_labels, tie_scores)
    expect(close(got, 0.99),
           f"Thresholds 0.99 and 0.4 both cost 400 here; keep the higher one, which raises fewer "
           f"alerts. Got {got!r} (TODO 4a)")
    print("choose_threshold() finds the threshold with the lowest expected cost")


def check_report():
    module = load()
    s3 = aws("s3")
    try:
        report = json.loads(s3.get_object(Bucket=BUCKET, Key=REPORT_KEY)["Body"].read())
    except Exception:  # noqa: BLE001
        fail(f"s3://{BUCKET}/{REPORT_KEY} not found. Click **Evaluate**.")
    val_labels, val_scores = module.read_predictions("predictions/validation.csv")
    test_labels, test_scores = module.read_predictions("predictions/test.csv")
    costs = (module.COST_FALSE_POSITIVE, module.COST_FALSE_NEGATIVE)
    chosen = ref_threshold(val_labels, val_scores, *costs)
    peeked = ref_threshold(test_labels, test_scores, *costs)
    threshold = report.get("threshold")
    if close(threshold, peeked) and not close(peeked, chosen):
        fail(f"The threshold {threshold} is the best one for the test set: it was tuned on test "
             "data. Choose it on the validation set (TODO 4b), then evaluate again.")
    expect(close(threshold, chosen),
           f"The report's threshold is {threshold!r}; the cheapest threshold on the validation set "
           f"is {chosen} (TODOs 1 and 4)")
    cm = ref_cm(test_labels, test_scores, chosen)
    expected = ref_metrics(cm)
    expected["auc"] = ref_auc(test_labels, test_scores)
    metrics = {k: v.get("value") for k, v in report.get("binary_classification_metrics", {}).items()}
    for name in ("precision", "recall", "f1", "auc"):
        expect(close(metrics.get(name), expected[name], 1e-6),
               f"The report's {name} is {metrics.get(name)!r}; expected {expected[name]:.4f} on the "
               "test set. Finish TODOs 1 to 3 and evaluate again.")

    cloudwatch = aws("cloudwatch")
    now = datetime.datetime.now(datetime.UTC)
    for metric, key in (("ROC_AUC", "auc"), ("Recall", "recall"), ("Precision", "precision")):
        points = cloudwatch.get_metric_statistics(
            Namespace=NAMESPACE, MetricName=metric,
            Dimensions=[{"Name": "ModelVersion", "Value": "v3"}],
            StartTime=now - datetime.timedelta(hours=3), EndTime=now + datetime.timedelta(minutes=5),
            Period=60, Statistics=["Maximum"])["Datapoints"]
        expect(points, f"No {metric} metric with ModelVersion=v3 in the {NAMESPACE} namespace. "
                       "Publish the metrics (TODO 5), then evaluate again.")
        latest = max(points, key=lambda p: p["Timestamp"])["Maximum"]
        expect(close(latest, expected[key], 1e-6),
               f"The {metric} metric is {latest}; expected {expected[key]:.4f}")
    print(f"Threshold {chosen} chosen on validation; test recall {expected['recall']:.3f}, precision "
          f"{expected['precision']:.3f}, ROC AUC {expected['auc']:.3f}; report in S3 and metrics in "
          "CloudWatch")


{"confusion": check_confusion, "metrics": check_metrics, "auc": check_auc,
 "threshold": check_threshold, "report": check_report}[step]()
