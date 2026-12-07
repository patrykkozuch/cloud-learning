"""Checks for the drift monitoring lab.

Usage: check.py bins|psi|quality|publish|alarm|rule|pipeline
"""

import bisect
import importlib
import json
import math
import os
import subprocess
import sys
import traceback
import uuid

from cloudlearn.checks import aws, expect, fail, workspace

BUCKET = "churn-monitoring"
ENDPOINT = "churn-endpoint"
CAPTURE_PREFIX = f"datacapture/{ENDPOINT}/AllTraffic"
NAMESPACE = "MLModels/Churn"
QUEUE = "churn-retraining-requests"
RULE = "churn-drift-retrain"
ALARM = "churn-feature-drift"
DAYS = ["2026-12-01", "2026-12-02", "2026-12-03"]
COLUMNS = ["age", "tenure_months", "monthly_spend", "support_calls", "plan", "prediction"]

step = sys.argv[1]


def load():
    os.chdir(workspace())
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("monitor")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"monitor.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args):
    try:
        return function(*args)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def close(a, b, tolerance=1e-6) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def same_shares(got, want) -> bool:
    return isinstance(got, list) and len(got) == len(want) and all(close(g, w) for g, w in zip(got, want, strict=True))


# --------------------------------------------------------------------------- reference


def ref_bins(values, edges):
    counts = [0] * (len(edges) + 1)
    for value in values:
        counts[bisect.bisect_right(edges, value)] += 1
    return [c / len(values) if values else 0.0 for c in counts]


def ref_psi(expected, actual, eps=1e-4):
    total = 0.0
    for e, a in zip(expected, actual, strict=True):
        e, a = max(e, eps), max(a, eps)
        total += (a - e) * math.log(a / e)
    return total


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# --------------------------------------------------------------------------- unit checks


def check_bins():
    monitor = load()
    edges = [10, 20, 30]
    values = [5, 10, 15, 20, 25, 30, 35, 40]
    got = call(monitor.bin_shares, values, edges)
    want = ref_bins(values, edges)
    expect(isinstance(got, list) and len(got) == len(edges) + 1,
           f"bin_shares(values, [10, 20, 30]) returned {got!r}. It must return one share per bin: "
           f"len(edges) + 1 = 4 shares (TODO 1).")
    if same_shares(got, ref_bins([v - 0.5 if v in edges else v for v in values], edges)):
        fail("A value equal to an edge belongs to the bin above it: with edges [10, 20, 30], 10 goes "
             "to bin 1 and 30 to the last bin. bisect.bisect_right(edges, value) gives that index (TODO 1).")
    expect(same_shares(got, want),
           f"bin_shares({values}, {edges}) returned {got}; expected {want}. Count each value in "
           "the bin bisect.bisect_right(edges, value), then divide by the number of values (TODO 1).")

    got = call(monitor.bin_shares, [1, 2, 500, 900], edges)
    expect(same_shares(got, [0.5, 0.0, 0.0, 0.5]),
           f"bin_shares([1, 2, 500, 900], {edges}) returned {got}; expected [0.5, 0.0, 0.0, 0.5]. The "
           "first and last bins are open-ended, so values far outside the baseline's range still "
           "count. Use the baseline's edges as they are; never recompute them from the current data.")

    calls = [0, 0, 1, 2, 5]
    got = call(monitor.bin_shares, calls, [0, 1, 2, 3])
    expect(same_shares(got, [0.0, 0.4, 0.2, 0.2, 0.2]),
           f"bin_shares({calls}, [0, 1, 2, 3]) returned {got}; expected [0.0, 0.4, 0.2, 0.2, 0.2], as "
           "the support_calls baseline counts them.")

    got = call(monitor.bin_shares, [], edges)
    expect(same_shares(got, [0.0] * 4),
           f"bin_shares([], {edges}) returned {got}; with no values every share is 0.")
    print("bin_shares() puts values in the baseline's bins, with open-ended first and last bins")


def check_psi():
    monitor = load()
    baseline, current = [0.30, 0.40, 0.20, 0.10], [0.20, 0.35, 0.25, 0.20]
    got = call(monitor.psi, baseline, current)
    want = ref_psi(baseline, current)
    expect(close(got, want),
           f"psi() returned {got!r} for the lesson's order value example; expected {want:.4f}. "
           "Sum (actual - expected) x ln(actual / expected) over the bins (TODO 2).")

    got = call(monitor.psi, [0.5, 0.5], [0.7, 0.3])
    expect(close(got, ref_psi([0.5, 0.5], [0.7, 0.3])),
           f"psi([0.5, 0.5], [0.7, 0.3]) returned {got!r}; expected {ref_psi([0.5, 0.5], [0.7, 0.3]):.4f}.")

    try:
        got = monitor.psi([0.0, 0.6, 0.4], [0.1, 0.5, 0.4])
        same = monitor.psi([0.0, 0.5, 0.5], [0.0, 0.5, 0.5])
    except (ZeroDivisionError, ValueError) as error:
        fail(f"psi() failed on an empty bin ({type(error).__name__}: {error}). A share of 0 makes "
             "the logarithm undefined: use max(share, eps) for both shares (TODO 2).")
    want = ref_psi([0.0, 0.6, 0.4], [0.1, 0.5, 0.4])
    expect(close(got, want),
           f"psi([0.0, 0.6, 0.4], [0.1, 0.5, 0.4]) returned {got!r}; expected {want:.4f}, with the "
           "empty baseline bin counted as eps = 0.0001. A new value range is real drift.")
    expect(close(same, 0.0), f"psi() of two identical distributions returned {same!r}; expected 0.")
    print("psi() matches the lesson's examples and handles empty bins")


QUALITY_BASELINE = {
    "monitoring_config": {"psi_threshold": 0.2, "max_type_error_share": 0.01},
    "features": {
        "tenure_months": {"type": "numeric", "min_completeness": 0.95, "edges": [], "shares": [1.0]},
        "support_calls": {"type": "numeric", "min_completeness": 0.99, "edges": [], "shares": [1.0]},
        "plan": {"type": "categorical", "min_completeness": 0.9, "categories": ["basic"], "shares": [1.0]},
    },
}


def quality_rows(missing_tenure=0, text_calls=0, bool_calls=0, numeric_plans=0) -> list[dict]:
    rows = [{"tenure_months": 12, "support_calls": 1, "plan": "basic"} for _ in range(100)]
    for i in range(missing_tenure):
        if i % 2:
            rows[i]["tenure_months"] = None
        else:
            del rows[i]["tenure_months"]
    for i in range(text_calls):
        rows[50 + i]["support_calls"] = "1"
    for i in range(bool_calls):
        rows[60 + i]["support_calls"] = True
    for i in range(numeric_plans):
        rows[70 + i]["plan"] = 3
    return rows


def found(monitor, rows) -> set:
    got = call(monitor.quality_violations, rows, QUALITY_BASELINE)
    expect(isinstance(got, list), f"quality_violations() returned {got!r}; it must return a list.")
    pairs = set()
    for violation in got:
        expect(isinstance(violation, dict)
               and {"feature_name", "constraint_check_type", "description"} <= set(violation)
               and all(isinstance(violation[k], str) and violation[k] for k in ("feature_name", "constraint_check_type", "description")),
               f"Each violation needs feature_name, constraint_check_type and description (text); got {violation!r}.")
        pairs.add((violation["feature_name"], violation["constraint_check_type"]))
    return pairs


def check_quality():
    monitor = load()
    got = found(monitor, quality_rows())
    expect(not got, f"Clean rows produced violations: {sorted(got)}.")

    got = found(monitor, quality_rows(missing_tenure=6))
    expect(("tenure_months", "data_type_check") not in got,
           "quality_violations() reports a data_type_check for tenure_months when some rows have None. "
           "None means no value: count it as missing for completeness, and check the types of the "
           "present values only (TODO 3).")
    expect(("tenure_months", "completeness_check") in got,
           "6 of 100 rows have no tenure_months (3 without the key, 3 with None), so completeness is "
           f"0.94, below the baseline's 0.95. quality_violations() found {sorted(got) or 'nothing'}; "
           "expected a completeness_check for tenure_months (TODO 3).")
    expect(got == {("tenure_months", "completeness_check")},
           f"Only tenure_months is incomplete, but quality_violations() found {sorted(got)}. Missing "
           "values aren't type errors: check the types of the present values only.")
    got = found(monitor, quality_rows(missing_tenure=5))
    expect(not got, "5 of 100 rows without tenure_months is a completeness of exactly 0.95, which is not "
                    f"below the minimum; quality_violations() found {sorted(got)}.")

    got = found(monitor, quality_rows(text_calls=2))
    expect(got == {("support_calls", "data_type_check")},
           "2% of support_calls values are text such as \"1\", above max_type_error_share (1%). "
           f"quality_violations() found {sorted(got) or 'nothing'}; expected a data_type_check for "
           "support_calls (TODO 3). Use is_number().")
    got = found(monitor, quality_rows(text_calls=1))
    expect(not got, f"1% of text values is not above the 1% limit; quality_violations() found {sorted(got)}.")
    got = found(monitor, quality_rows(bool_calls=2))
    expect(got == {("support_calls", "data_type_check")},
           "true and false are not numbers for a numeric feature (Python's bool is a subclass of int, "
           f"so use is_number()); quality_violations() found {sorted(got) or 'nothing'}.")
    got = found(monitor, quality_rows(numeric_plans=2))
    expect(got == {("plan", "data_type_check")},
           f"plan is categorical, so the number 3 is the wrong type; quality_violations() found {sorted(got) or 'nothing'}.")

    got = found(monitor, quality_rows(missing_tenure=10, text_calls=5))
    expect(got == {("tenure_months", "completeness_check"), ("support_calls", "data_type_check")},
           f"With missing tenure and text support calls, expected both violations; found {sorted(got)}.")
    print("quality_violations() reports completeness and data type problems in Model Monitor's format")


# --------------------------------------------------------------------------- publish


def validate(service: str, operation: str, params: dict) -> None:
    import botocore.session
    from botocore.validate import ParamValidator

    shape = botocore.session.get_session().get_service_model(service).operation_model(operation).input_shape
    report = ParamValidator().validate(params, shape)
    if report.has_errors():
        fail(f"The {operation} request is invalid:\n{report.generate_report()}")


class FakeCloudWatch:
    def __init__(self):
        self.calls = []

    def put_metric_data(self, **kwargs):
        validate("cloudwatch", "PutMetricData", kwargs)
        self.calls.append(kwargs)
        return {}

    def __getattr__(self, name):
        fail(f"publish() called cloudwatch.{name}(); it only needs put_metric_data().")


class FakeEvents:
    def __init__(self, failed: bool = False):
        self.calls = []
        self.failed = failed

    def put_events(self, **kwargs):
        validate("events", "PutEvents", kwargs)
        self.calls.append(kwargs)
        if self.failed:
            return {"FailedEntryCount": 1, "Entries": [{"ErrorCode": "InternalException", "ErrorMessage": "Try again"}]}
        return {"FailedEntryCount": 0, "Entries": [{"EventId": str(uuid.uuid4())}]}

    def __getattr__(self, name):
        fail(f"publish() called events.{name}(); it only needs put_events().")


REPORT = {
    "endpoint": ENDPOINT,
    "window": "2026-12-02",
    "rows": 360,
    "psi": {"age": 0.5741, "tenure_months": 0.5857, "monthly_spend": 0.0342, "support_calls": 0.0083,
            "plan": 0.1571, "prediction": 0.2853},
    "max_psi": 0.5857,
    "drifted_features": ["age", "tenure_months", "prediction"],
    "data_quality_violations": 0,
    "violations": [],
    "report_uri": "s3://churn-monitoring/reports/churn-endpoint/2026/12/02/constraint_violations.json",
}


def dims(datum) -> dict:
    return {d["Name"]: d["Value"] for d in datum.get("Dimensions", [])}


def check_publish():
    monitor = load()
    cloudwatch, events = FakeCloudWatch(), FakeEvents()
    call(monitor.publish, json.loads(json.dumps(REPORT)), cloudwatch, events)

    expect(cloudwatch.calls, "publish() didn't call cloudwatch.put_metric_data() (TODO 4a).")
    namespaces = {c["Namespace"] for c in cloudwatch.calls}
    expect(namespaces == {NAMESPACE}, f"Metrics went to {sorted(namespaces)}; use NAMESPACE ({NAMESPACE}).")
    data = [d for c in cloudwatch.calls for d in c["MetricData"]]

    def find(name, dimensions):
        matches = [d for d in data if d["MetricName"] == name and dims(d) == dimensions]
        return matches[0] if matches else None

    for column, value in REPORT["psi"].items():
        want = {"Endpoint": ENDPOINT, "Feature": column}
        datum = find("FeaturePSI", want)
        if datum is None:
            sent = [(d["MetricName"], dims(d)) for d in data if d["MetricName"] == "FeaturePSI"]
            fail(f"No FeaturePSI metric with the dimensions {want}. Sent FeaturePSI metrics: {sent or 'none'} (TODO 4a).")
        expect(close(datum.get("Value"), value), f"FeaturePSI for {column} is {datum.get('Value')}; expected {value}.")
    for name, value in (("MaxPSI", REPORT["max_psi"]), ("DataQualityViolations", 0)):
        datum = find(name, {"Endpoint": ENDPOINT})
        if datum is None:
            sent = [dims(d) for d in data if d["MetricName"] == name]
            fail(f"No {name} metric with exactly the dimension Endpoint={ENDPOINT} (sent: {sent or 'none'}). "
                 "CloudWatch treats every combination of dimensions as a separate metric, and the alarms "
                 "watch the metric with only the Endpoint dimension (TODO 4a).")
        expect(close(datum.get("Value"), value), f"{name} is {datum.get('Value')}; expected {value}.")

    expect(len(events.calls) == 1 and len(events.calls[0]["Entries"]) == 1,
           f"publish() should send exactly one event; it made {len(events.calls)} put_events() calls (TODO 4b).")
    entry = events.calls[0]["Entries"][0]
    expect(entry.get("Source") == "ml.monitoring" and entry.get("DetailType") == "Data drift report",
           f"The event's Source is {entry.get('Source')!r} and DetailType {entry.get('DetailType')!r}; "
           "use EVENT_SOURCE and EVENT_DETAIL_TYPE, which the rule matches.")
    try:
        detail = json.loads(entry.get("Detail", ""))
    except ValueError:
        fail(f"Detail must be a JSON string (json.dumps(...)); got {entry.get('Detail')!r}.")
    keys = ["endpoint", "window", "max_psi", "drifted_features", "data_quality_violations", "report_uri"]
    missing = [k for k in keys if k not in detail]
    expect(not missing, f"The event's detail is missing {missing} (TODO 4b).")
    expect(is_number(detail["max_psi"]) and is_number(detail["data_quality_violations"]),
           f"max_psi is {detail['max_psi']!r} and data_quality_violations {detail['data_quality_violations']!r}. "
           "Send them as JSON numbers: EventBridge's numeric matching never matches text such as \"0.5857\".")
    expect(close(detail["max_psi"], REPORT["max_psi"]) and detail["window"] == REPORT["window"]
           and detail["drifted_features"] == REPORT["drifted_features"],
           f"The event's detail doesn't match the report: {detail}.")

    failing = FakeEvents(failed=True)
    try:
        monitor.publish(json.loads(json.dumps(REPORT)), FakeCloudWatch(), failing)
    except Exception:  # noqa: BLE001 - any exception stops the job, which is what matters
        pass
    else:
        fail("PutEvents answered FailedEntryCount 1, and publish() carried on as if the event was sent. "
             "PutEvents doesn't raise for failed entries: check FailedEntryCount and raise RuntimeError (TODO 4b).")
    print("publish() sends FeaturePSI, MaxPSI and DataQualityViolations, then one drift event with numeric fields")


# --------------------------------------------------------------------------- infrastructure


def check_alarm():
    alarms = aws("cloudwatch").describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]
    expect(alarms, f"There is no alarm named {ALARM}. Click **Apply**.")
    alarm = alarms[0]
    expect(alarm.get("Namespace") == NAMESPACE and alarm.get("MetricName") == "MaxPSI"
           and {d["Name"]: d["Value"] for d in alarm.get("Dimensions", [])} == {"Endpoint": ENDPOINT},
           f"The alarm watches {alarm.get('Namespace')}/{alarm.get('MetricName')} {alarm.get('Dimensions')}; "
           f"it should watch {NAMESPACE}/MaxPSI with the dimension Endpoint={ENDPOINT}.")
    expect(alarm.get("Statistic") == "Maximum" and alarm.get("Period") == 86400,
           f"The alarm uses {alarm.get('Statistic')} over {alarm.get('Period')} seconds; keep Maximum over a day (86400).")
    expect(alarm.get("ComparisonOperator") == "GreaterThanThreshold" and close(alarm.get("Threshold"), 0.2),
           f"The alarm compares {alarm.get('ComparisonOperator')} {alarm.get('Threshold')}; it should be GreaterThanThreshold 0.2.")
    periods, datapoints = alarm.get("EvaluationPeriods"), alarm.get("DatapointsToAlarm", alarm.get("EvaluationPeriods"))
    if periods == 1:
        fail("The alarm looks at a single daily run (evaluation_periods = 1), so one noisy day pages the "
             "team. Make it 2 of the last 3 days: evaluation_periods = 3 and datapoints_to_alarm = 2 (TODO 5).")
    expect((periods, datapoints) == (3, 2),
           f"The alarm needs {datapoints} of the last {periods} days above the threshold; it should be 2 of 3 "
           "(evaluation_periods = 3, datapoints_to_alarm = 2) (TODO 5).")
    expect(any(arn.endswith(":ml-team-alerts") for arn in alarm.get("AlarmActions", [])),
           "The alarm should notify the ml-team-alerts topic.")
    print("The drift alarm fires when MaxPSI is above 0.2 on 2 of the last 3 days")


def queue_url() -> str:
    try:
        return aws("sqs").get_queue_url(QueueName=QUEUE)["QueueUrl"]
    except Exception:  # noqa: BLE001
        fail(f"There is no queue named {QUEUE}. Click **Apply**.")


def drain(url: str, rounds: int = 3) -> list[dict]:
    sqs, events, empty = aws("sqs"), [], 0
    for _ in range(20):
        messages = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", [])
        for message in messages:
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
            try:
                events.append(json.loads(message["Body"]))
            except ValueError:
                events.append({"detail": {}, "body": message["Body"]})
        empty = 0 if messages else empty + 1
        if empty >= rounds:
            break
    return events


def drift_event(**detail) -> dict:
    full = {"endpoint": ENDPOINT, "window": "2026-12-09", "drifted_features": [], "report_uri": "s3://x/y.json", **detail}
    return {"id": str(uuid.uuid4()), "account": "000000000000", "source": "ml.monitoring",
            "detail-type": "Data drift report", "time": "2026-12-10T06:00:00Z", "region": "us-east-1",
            "resources": [], "detail": full}


def check_rule():
    events = aws("events")
    try:
        rule = events.describe_rule(Name=RULE)
    except Exception:  # noqa: BLE001
        fail(f"There is no EventBridge rule named {RULE}. Click **Apply**.")
    pattern = rule.get("EventPattern", "{}")

    def matches(**detail) -> bool:
        return events.test_event_pattern(EventPattern=pattern, Event=json.dumps(drift_event(**detail)))["Result"]

    cases = [
        (dict(max_psi=0.035, data_quality_violations=0), False,
         "A stable report (max_psi 0.035) would start retraining. Match max_psi with a numeric filter: "
         "[{ numeric = [\">\", 0.2] }] (TODO 6)."),
        (dict(max_psi=0.586, data_quality_violations=0), True,
         "A report with real drift and clean data (max_psi 0.586, no violations) doesn't match the rule (TODO 6)."),
        (dict(max_psi=0.875, data_quality_violations=2), False,
         "A report with 2 data quality violations would start retraining on broken inputs. Also match "
         "data_quality_violations = [0] (TODO 6)."),
        (dict(max_psi=0.2, data_quality_violations=0), False,
         "A max_psi of exactly 0.2 is not above the threshold; use \">\" rather than \">=\" (TODO 6)."),
        (dict(max_psi=0.6, data_quality_violations=0, endpoint="fraud-endpoint"), False,
         "Reports for other endpoints (fraud-endpoint) would start the churn model's retraining; keep the endpoint filter."),
    ]
    for detail, want, message in cases:
        expect(matches(**detail) == want, message)

    targets = events.list_targets_by_rule(Rule=RULE)["Targets"]
    expect(any(t["Arn"].endswith(f":{QUEUE}") for t in targets),
           f"The rule's targets are {[t['Arn'] for t in targets]}; it should target the {QUEUE} queue.")
    url = queue_url()
    drain(url, rounds=1)
    marker = f"check-{uuid.uuid4()}"
    event = drift_event(max_psi=0.586, data_quality_violations=0, window=marker)
    events.put_events(Entries=[{"Source": "ml.monitoring", "DetailType": "Data drift report",
                                "Detail": json.dumps(event["detail"])}])
    delivered = drain(url)
    expect(any(e.get("detail", {}).get("window") == marker for e in delivered),
           f"A matching event didn't reach {QUEUE}. Check the rule's target, then click **Apply**.")
    print("Only drift above 0.2 with clean data queues a retraining request")


# --------------------------------------------------------------------------- end to end


def ref_report(rows, baseline) -> set:
    """(feature, check type) pairs that the day's constraint_violations.json must contain."""
    pairs = set()
    limit = baseline["monitoring_config"]["max_type_error_share"]
    for name, spec in baseline["features"].items():
        present = [row[name] for row in rows if row.get(name) is not None]
        if len(present) / len(rows) < spec["min_completeness"]:
            pairs.add((name, "completeness_check"))
        good = is_number if spec["type"] == "numeric" else (lambda v: isinstance(v, str))
        if present and sum(1 for v in present if not good(v)) / len(present) > limit:
            pairs.add((name, "data_type_check"))
        values = [v for v in (row.get(name) for row in rows) if good(v)]
        if spec["type"] == "numeric":
            score = ref_psi(spec["shares"], ref_bins(values, spec["edges"]))
        else:
            counts = [sum(1 for v in values if v == c) for c in spec["categories"]]
            other = len(values) - sum(counts)
            score = ref_psi(spec["shares"] + [0.0], [c / len(values) for c in [*counts, other]])
        if score > baseline["monitoring_config"]["psi_threshold"]:
            pairs.add((name, "baseline_drift_check"))
    prediction = baseline["prediction"]
    score = ref_psi(prediction["shares"], ref_bins([r["prediction"] for r in rows], prediction["edges"]))
    if score > baseline["monitoring_config"]["psi_threshold"]:
        pairs.add(("prediction", "baseline_drift_check"))
    return pairs


def read_rows(s3, day) -> list[dict]:
    rows = []
    prefix = f"{CAPTURE_PREFIX}/{day.replace('-', '/')}/"
    for item in s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("Contents", []):
        for line in s3.get_object(Bucket=BUCKET, Key=item["Key"])["Body"].read().decode().splitlines():
            if line.strip():
                capture = json.loads(line)["captureData"]
                row = json.loads(capture["endpointInput"]["data"])
                row["prediction"] = json.loads(capture["endpointOutput"]["data"])["churn_probability"]
                rows.append(row)
    return rows


def check_pipeline():
    s3 = aws("s3")
    try:
        baseline = json.loads(s3.get_object(Bucket=BUCKET, Key="baseline/baseline.json")["Body"].read())
    except Exception:  # noqa: BLE001
        fail(f"s3://{BUCKET}/baseline/baseline.json doesn't exist. Click **Apply**.")
    rows = {day: read_rows(s3, day) for day in DAYS}
    empty = [day for day, r in rows.items() if not r]
    expect(not empty, f"There is no captured traffic for {', '.join(empty)}. Click **Simulate traffic**.")

    url = queue_url()
    drain(url, rounds=1)
    for day in DAYS:
        result = subprocess.run([sys.executable, "monitor.py", day], cwd=workspace(), capture_output=True,
                                text=True, timeout=120)
        if result.returncode != 0:
            output = (result.stdout + result.stderr).strip().splitlines()
            fail(f"python monitor.py {day} failed:\n" + "\n".join(output[-12:]))

    for day in DAYS:
        key = f"reports/{ENDPOINT}/{day.replace('-', '/')}/constraint_violations.json"
        try:
            report = json.loads(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read())
        except Exception:  # noqa: BLE001
            fail(f"monitor.py {day} didn't write s3://{BUCKET}/{key}.")
        got = {(v.get("feature_name"), v.get("constraint_check_type")) for v in report.get("violations", [])}
        want = ref_report(rows[day], baseline)
        expect(got == want, f"The {day} report lists {sorted(got) or 'no violations'}; expected {sorted(want) or 'none'}.")

    metrics = aws("cloudwatch").list_metrics(Namespace=NAMESPACE)["Metrics"]
    names = {(m["MetricName"], tuple(sorted((d["Name"], d["Value"]) for d in m["Dimensions"]))) for m in metrics}
    for column in COLUMNS:
        expect(("FeaturePSI", (("Endpoint", ENDPOINT), ("Feature", column))) in names,
               f"CloudWatch has no FeaturePSI metric for {column}.")
    for name in ("MaxPSI", "DataQualityViolations"):
        expect((name, (("Endpoint", ENDPOINT),)) in names, f"CloudWatch has no {name} metric for {ENDPOINT}.")

    delivered = drain(url)
    windows = sorted(e.get("detail", {}).get("window", "?") for e in delivered)
    expect(windows == ["2026-12-02"],
           f"After the three runs the retraining queue received requests for {windows or 'no day'}; "
           "only 2026-12-02 has drift with clean data. The 2026-12-03 report shows the same drift, but its "
           "inputs are broken, so the fix belongs upstream.")
    print("Three days end to end: one stable day, one retraining request, one data quality incident")


checks = {"bins": check_bins, "psi": check_psi, "quality": check_quality, "publish": check_publish,
          "alarm": check_alarm, "rule": check_rule, "pipeline": check_pipeline}
if step not in checks:
    fail(f"Unknown check {step!r}; use one of {', '.join(checks)}")
checks[step]()
