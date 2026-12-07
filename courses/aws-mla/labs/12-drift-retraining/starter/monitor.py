"""Daily drift and data quality job for the churn endpoint.

Reads one day of captured traffic from S3, compares it with the training baseline, writes a
violations report in SageMaker Model Monitor's format, publishes CloudWatch metrics and sends one
EventBridge event, which the retraining rule may route to the retraining queue.

Usage: python monitor.py 2026-12-02
"""

import bisect
import json
import math
import sys

import boto3

BUCKET = "churn-monitoring"
ENDPOINT = "churn-endpoint"
CAPTURE_PREFIX = f"datacapture/{ENDPOINT}/AllTraffic"
BASELINE_KEY = "baseline/baseline.json"
REPORT_PREFIX = f"reports/{ENDPOINT}"
NAMESPACE = "MLModels/Churn"
EVENT_SOURCE = "ml.monitoring"
EVENT_DETAIL_TYPE = "Data drift report"


# --------------------------------------------------------------------------- captured data


def read_capture(s3, day: str) -> list[dict]:
    """One row per captured request: the request's fields plus the model's "prediction"."""
    rows = []
    prefix = f"{CAPTURE_PREFIX}/{day.replace('-', '/')}/"
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        for item in page.get("Contents", []):
            body = s3.get_object(Bucket=BUCKET, Key=item["Key"])["Body"].read().decode()
            for line in body.splitlines():
                if line.strip():
                    capture = json.loads(line)["captureData"]
                    row = json.loads(capture["endpointInput"]["data"])
                    row["prediction"] = json.loads(capture["endpointOutput"]["data"])["churn_probability"]
                    rows.append(row)
    return rows


def is_number(value) -> bool:
    """True for real numbers; False for text, booleans, None, NaN and infinity."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# --------------------------------------------------------------------------- drift


def bin_shares(values: list[float], edges: list[float]) -> list[float]:
    """Share of the values in each of the len(edges) + 1 bins that the baseline defined.

    Bin 0 holds values below edges[0], bin i holds values from edges[i - 1] up to, but not
    including, edges[i], and the last bin holds values at or above edges[-1]. So a value equal to
    an edge belongs to the bin above it, and the open-ended first and last bins count new
    extremes. Return all zeros when there are no values.
    """
    # TODO 1: count the values in each bin, using the baseline's edges as they are (never
    # recompute them from the current data). bisect.bisect_right(edges, value) is the index of
    # the bin a value belongs to. Then divide each count by the number of values.
    return []


def category_shares(values: list[str], categories: list[str]) -> list[float]:
    """Share of each baseline category, then one last share for categories the baseline never saw."""
    counts = [0] * (len(categories) + 1)
    for value in values:
        counts[categories.index(value) if value in categories else -1] += 1
    return [count / len(values) if values else 0.0 for count in counts]


def psi(expected: list[float], actual: list[float], eps: float = 1e-4) -> float:
    """Population stability index between two lists of bin shares.

    PSI = sum over bins of (actual - expected) x ln(actual / expected). An empty bin would make
    the logarithm undefined, so a share below eps counts as eps.
    """
    # TODO 2: add up (a - e) * math.log(a / e) over the pairs of shares in
    # zip(expected, actual, strict=True), after raising each share to at least eps.
    return 0.0


def drift(rows: list[dict], baseline: dict) -> dict[str, float]:
    """PSI for every feature and for the prediction, from valid values only."""
    scores = {}
    for name, spec in baseline["features"].items():
        values = [row.get(name) for row in rows]
        if spec["type"] == "numeric":
            current = bin_shares([v for v in values if is_number(v)], spec["edges"])
            scores[name] = psi(spec["shares"], current)
        else:
            current = category_shares([v for v in values if isinstance(v, str)], spec["categories"])
            scores[name] = psi(spec["shares"] + [0.0], current)
    prediction = baseline["prediction"]
    predictions = [row["prediction"] for row in rows if is_number(row.get("prediction"))]
    scores["prediction"] = psi(prediction["shares"], bin_shares(predictions, prediction["edges"]))
    return scores


# --------------------------------------------------------------------------- data quality


def quality_violations(rows: list[dict], baseline: dict) -> list[dict]:
    """Data quality violations, in SageMaker Model Monitor's constraint_violations.json format.

    For each feature in baseline["features"]:
    - completeness_check: the share of rows with a value is below the feature's
      min_completeness (a missing key and None both mean no value);
    - data_type_check: more than baseline["monitoring_config"]["max_type_error_share"] of the
      present values have the wrong type. Numeric features need numbers (is_number), and
      categorical features need text.
    Each violation is a dict with feature_name, constraint_check_type and description.
    """
    limit = baseline["monitoring_config"]["max_type_error_share"]
    violations = []
    for name, spec in baseline["features"].items():
        present = [row[name] for row in rows if row.get(name) is not None]
        # TODO 3: compare len(present) / len(rows) with spec["min_completeness"], and the share
        # of present values with the wrong type with limit. Append a violation for each problem,
        # for example {"feature_name": name, "constraint_check_type": "completeness_check",
        # "description": "Completeness 0.64 is below the baseline's minimum of 0.99"}.
    return violations


# --------------------------------------------------------------------------- report and publishing


def build_report(day: str, rows: list[dict], baseline: dict, scores: dict, quality: list[dict]) -> dict:
    threshold = baseline["monitoring_config"]["psi_threshold"]
    drifted = [name for name, value in scores.items() if value > threshold]
    drift_violations = [
        {"feature_name": name, "constraint_check_type": "baseline_drift_check",
         "description": f"PSI {scores[name]:.3f} is above the threshold of {threshold}"}
        for name in drifted
    ]
    return {
        "endpoint": ENDPOINT,
        "window": day,
        "rows": len(rows),
        "psi": {name: round(value, 4) for name, value in scores.items()},
        "max_psi": round(max(scores.values()), 4),
        "drifted_features": drifted,
        "data_quality_violations": len(quality),
        "violations": quality + drift_violations,
        "report_uri": f"s3://{BUCKET}/{REPORT_PREFIX}/{day.replace('-', '/')}/constraint_violations.json",
    }


def publish(report: dict, cloudwatch, events) -> None:
    """Publish the drift metrics, then send one drift event.

    Metrics, all in NAMESPACE and all with the dimension Endpoint = report["endpoint"]:
    - FeaturePSI for each entry of report["psi"], with a second dimension Feature = its name
    - MaxPSI = report["max_psi"]
    - DataQualityViolations = report["data_quality_violations"]
    Then one event with Source EVENT_SOURCE, DetailType EVENT_DETAIL_TYPE and a Detail holding
    the report's endpoint, window, max_psi, drifted_features, data_quality_violations and
    report_uri. PutEvents doesn't raise when an entry fails, so raise RuntimeError yourself when
    the response's FailedEntryCount isn't 0.
    """
    endpoint = [{"Name": "Endpoint", "Value": report["endpoint"]}]
    # TODO 4a: build one MetricData entry per metric, such as {"MetricName": "MaxPSI",
    # "Dimensions": endpoint, "Value": report["max_psi"], "Unit": "None"}, and send them all
    # with cloudwatch.put_metric_data(Namespace=NAMESPACE, MetricData=...).

    keys = ["endpoint", "window", "max_psi", "drifted_features", "data_quality_violations", "report_uri"]
    # TODO 4b: send the event with events.put_events(Entries=[{...}]); the Detail is the JSON
    # text of {key: report[key] for key in keys}. Check the response's FailedEntryCount.


def summary(report: dict) -> str:
    lines = [f"{report['window']}: {report['rows']} captured requests compared with the training baseline"]
    for name, value in report["psi"].items():
        lines.append(f"  {name:<14} PSI {value:.3f}{'  drift' if name in report['drifted_features'] else ''}")
    quality = [v for v in report["violations"] if v["constraint_check_type"] != "baseline_drift_check"]
    lines.append(f"Data quality violations: {len(quality) or 'none'}")
    lines += [f"  {v['feature_name']}: {v['constraint_check_type']} - {v['description']}" for v in quality]
    lines.append(f"Report: {report['report_uri']}")
    lines.append(f"Published {len(report['psi']) + 2} metrics and the drift event (max PSI {report['max_psi']:.3f})")
    return "\n".join(lines)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python monitor.py YYYY-MM-DD")
    day = sys.argv[1]
    s3 = boto3.client("s3")
    baseline = json.loads(s3.get_object(Bucket=BUCKET, Key=BASELINE_KEY)["Body"].read())
    rows = read_capture(s3, day)
    if not rows:
        sys.exit(f"No captured requests for {day}. Click Simulate traffic first.")
    report = build_report(day, rows, baseline, drift(rows, baseline), quality_violations(rows, baseline))
    key = report["report_uri"].removeprefix(f"s3://{BUCKET}/")
    s3.put_object(Bucket=BUCKET, Key=key, ContentType="application/json",
                  Body=json.dumps({"violations": report["violations"]}, indent=2).encode())
    s3.put_object(Bucket=BUCKET, Key=key.replace("constraint_violations", "drift_report"),
                  ContentType="application/json", Body=json.dumps(report, indent=2).encode())
    publish(report, boto3.client("cloudwatch"), boto3.client("events"))
    print(summary(report))


if __name__ == "__main__":
    main()
