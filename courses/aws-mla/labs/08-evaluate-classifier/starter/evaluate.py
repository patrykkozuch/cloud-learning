"""Evaluate the fraud model: metrics, a cost-based threshold, an evaluation report and metrics.

The model has already scored two held-out sets. The threshold is chosen on the validation
set, and the final numbers are reported on the test set, which nothing else has touched.
"""

import csv
import json

import boto3

MODEL_VERSION = "v3"
BUCKET = "ml-model-evaluation"
REPORT_KEY = f"fraud/{MODEL_VERSION}/evaluation.json"
NAMESPACE = "MLModels/FraudDetector"
COST_FALSE_POSITIVE = 5.0  # a legitimate payment blocked and reviewed
COST_FALSE_NEGATIVE = 400.0  # the average loss from a fraud the model missed


def read_predictions(path: str) -> tuple[list[int], list[float]]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [int(r["label"]) for r in rows], [float(r["score"]) for r in rows]


def confusion_matrix(labels: list[int], scores: list[float], threshold: float) -> dict:
    """Counts of true and false positives and negatives; score >= threshold means fraud."""
    cm = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    # TODO 1: count each prediction. A transaction is predicted as fraud when its score is at
    # least the threshold. tp: predicted fraud and is fraud (label 1); fp: predicted fraud but
    # legitimate; fn: missed fraud; tn: correctly left alone.
    return cm


def classification_metrics(cm: dict) -> dict:
    """Accuracy, precision, recall, specificity and F1; a ratio with a zero denominator is 0."""

    def ratio(a: float, b: float) -> float:
        return a / b if b else 0.0

    # TODO 2: precision = TP / (TP + FP), recall = TP / (TP + FN), specificity = TN / (TN + FP),
    # and F1 = 2 * precision * recall / (precision + recall). Use ratio() so an empty
    # denominator gives 0 instead of an error.
    return {
        "accuracy": ratio(cm["tp"] + cm["tn"], sum(cm.values())),
        "precision": 0.0,
        "recall": 0.0,
        "specificity": 0.0,
        "f1": 0.0,
    }


def roc_auc(labels: list[int], scores: list[float]) -> float:
    """The probability that a random fraud scores higher than a random legitimate payment.

    Compare every positive with every negative: a higher positive score counts 1, a tie 0.5.
    """
    positives = [s for s, y in zip(scores, labels, strict=True) if y == 1]
    negatives = sorted(s for s, y in zip(scores, labels, strict=True) if y == 0)
    # TODO 3: for each positive score p, count the negatives scored below p (each counts 1) and
    # the negatives with exactly p (each counts 0.5). AUC is that total divided by
    # len(positives) * len(negatives). _count_below(negatives, p) counts the scores below p, and
    # _count_below(negatives, p, inclusive=True) the scores below or equal to p; a plain double
    # loop also works, it's just slower.
    return 0.5


def _count_below(sorted_values: list[float], value: float, inclusive: bool = False) -> int:
    """Binary search: how many sorted values are below (or at most) value."""
    lo, hi = 0, len(sorted_values)
    while lo < hi:
        mid = (lo + hi) // 2
        if sorted_values[mid] < value or (inclusive and sorted_values[mid] == value):
            lo = mid + 1
        else:
            hi = mid
    return lo


def average_precision(labels: list[int], scores: list[float]) -> float:
    """PR AUC as average precision: the mean precision at the rank of each fraud."""
    ranked = sorted(zip(scores, labels, strict=True), key=lambda pair: -pair[0])
    found, total = 0, 0.0
    for rank, (_, label) in enumerate(ranked, start=1):
        if label == 1:
            found += 1
            total += found / rank
    return total / max(found, 1)


def expected_cost(cm: dict) -> float:
    return COST_FALSE_POSITIVE * cm["fp"] + COST_FALSE_NEGATIVE * cm["fn"]


def choose_threshold(labels: list[int], scores: list[float]) -> float:
    """The candidate threshold with the lowest expected cost; on a tie, the highest one."""
    # TODO 4a: try every distinct score as a threshold, from the highest down. Compute the
    # confusion matrix and expected_cost() for each, and return the threshold with the lowest
    # cost. When two thresholds cost the same, keep the higher one (fewer alerts to review).
    return 0.5


def publish_metrics(cloudwatch, metrics: dict) -> None:
    """One custom metric per value, with the model version as a dimension."""
    # TODO 5: publish every metric with cloudwatch.put_metric_data(): Namespace=NAMESPACE, and
    # in MetricData one entry per metric with MetricName (the dict key), Value, Unit "None" and
    # Dimensions [{"Name": "ModelVersion", "Value": MODEL_VERSION}], so dashboards and alarms
    # can compare model versions.


def main() -> None:
    val_labels, val_scores = read_predictions("predictions/validation.csv")
    test_labels, test_scores = read_predictions("predictions/test.csv")

    # TODO 4b: this tunes the threshold on the test set, so the test results are no longer an
    # unbiased estimate of production. Choose the threshold on the validation set instead.
    threshold = choose_threshold(test_labels, test_scores)
    cm = confusion_matrix(test_labels, test_scores, threshold)
    metrics = classification_metrics(cm)
    metrics["auc"] = roc_auc(test_labels, test_scores)
    metrics["pr_auc"] = average_precision(test_labels, test_scores)
    report = {
        "model_version": MODEL_VERSION,
        "threshold": threshold,
        "confusion_matrix": cm,
        "test_expected_cost": expected_cost(cm),
        "binary_classification_metrics": {name: {"value": value} for name, value in metrics.items()},
    }

    s3 = boto3.client("s3")
    if BUCKET not in [b["Name"] for b in s3.list_buckets().get("Buckets", [])]:
        s3.create_bucket(Bucket=BUCKET)
    s3.put_object(Bucket=BUCKET, Key=REPORT_KEY, Body=json.dumps(report, indent=2).encode(),
                  ContentType="application/json")
    publish_metrics(boto3.client("cloudwatch"), {
        "ROC_AUC": metrics["auc"], "PR_AUC": metrics["pr_auc"], "Precision": metrics["precision"],
        "Recall": metrics["recall"], "F1": metrics["f1"],
    })

    print(f"Threshold: {threshold}")
    print(f"Test confusion matrix: {cm}")
    for name, value in metrics.items():
        print(f"  {name:<12}{value:.4f}")
    print(f"Expected cost on test: {expected_cost(cm):,.0f} EUR")
    print(f"Report: s3://{BUCKET}/{REPORT_KEY}; metrics in CloudWatch namespace {NAMESPACE}")


if __name__ == "__main__":
    main()
