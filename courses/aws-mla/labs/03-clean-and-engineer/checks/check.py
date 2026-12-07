"""Checks for the cleaning and feature engineering lab.

Usage: check.py clean|fit|transform|csv|output
"""

import copy
import csv
import hashlib
import importlib
import json
import math
import os
import statistics
import sys
import traceback
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

BUCKET = "ml-feature-prep"
PREFIX = "churn"
PLANS = {"basic": 0, "standard": 1, "premium": 2}
TOLERANCE = 1e-6

step = sys.argv[1]


def load():
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("prepare")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"prepare.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args):
    try:
        return function(*args)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def close(a, b, tolerance=TOLERANCE) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=tolerance, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


# --------------------------------------------------------------------------- reference


def ref_parse(row):
    def number(text, kind=float):
        text = text.strip()
        return kind(text) if text else None

    return {
        "customer_id": row["customer_id"].strip(),
        "age": number(row["age"]),
        "region": row["region"],
        "plan": row["plan"],
        "monthly_spend": number(row["monthly_spend"]),
        "tenure_months": number(row["tenure_months"], int),
        "signup_hour": number(row["signup_hour"], int),
        "churned": int(row["churned"]),
    }


def ref_clean(rows):
    seen, cleaned = set(), []
    for row in rows:
        if row["customer_id"] in seen:
            continue
        seen.add(row["customer_id"])
        row = dict(row, region=row["region"].strip().lower(), plan=row["plan"].strip().lower())
        if row["age"] is not None and not 18 <= row["age"] <= 100:
            row["age"] = None
        cleaned.append(row)
    return cleaned


def ref_split(rows):
    train, validation = [], []
    for row in rows:
        bucket = int(hashlib.sha256(row["customer_id"].encode()).hexdigest(), 16) % 100
        (validation if bucket < 20 else train).append(row)
    return train, validation


def ref_fit(train, method="exclusive", std=statistics.pstdev, impute=True, cap=True):
    ages = [r["age"] for r in train if r["age"] is not None]
    spends = [r["monthly_spend"] for r in train if r["monthly_spend"] is not None]
    median = statistics.median(spends)
    q1, _, q3 = statistics.quantiles(spends, n=4, method=method)
    spend_cap = q3 + 1.5 * (q3 - q1)
    logs = []
    for row in train:
        spend = row["monthly_spend"]
        if spend is None:
            if not impute:
                continue
            spend = median
        logs.append(math.log1p(min(spend, spend_cap) if cap else spend))
    tenures = [r["tenure_months"] for r in train]
    return {
        "age_median": statistics.median(ages),
        "spend_median": median,
        "spend_cap": spend_cap,
        "log_spend_mean": statistics.fmean(logs),
        "log_spend_std": std(logs),
        "tenure_mean": statistics.fmean(tenures),
        "tenure_std": std(tenures),
        "regions": sorted({r["region"] for r in train}),
    }


def fit_variants(train, **kwargs):
    """Accept either quantile method and either standard deviation."""
    return [ref_fit(train, method, std, **kwargs)
            for method in ("exclusive", "inclusive")
            for std in (statistics.pstdev, statistics.stdev)]


def matches(params, expected) -> bool:
    for key, value in expected.items():
        if key == "regions":
            if list(params.get(key, [])) != value:
                return False
        elif not close(params.get(key), value, 1e-4):
            return False
    return True


def feature_names(params):
    base = ["age", "age_missing", "spend_log_z", "tenure_z", "plan", "hour_sin", "hour_cos"]
    return base + [f"region_{region}" for region in params["regions"]]


def ref_transform(row, params):
    missing = row["age"] is None
    spend = params["spend_median"] if row["monthly_spend"] is None else row["monthly_spend"]
    spend = min(spend, params["spend_cap"])
    angle = 2 * math.pi * row["signup_hour"] / 24
    return [
        params["age_median"] if missing else row["age"],
        1.0 if missing else 0.0,
        (math.log1p(spend) - params["log_spend_mean"]) / params["log_spend_std"],
        (row["tenure_months"] - params["tenure_mean"]) / params["tenure_std"],
        float(PLANS[row["plan"]]),
        math.sin(angle),
        math.cos(angle),
        *[1.0 if row["region"] == region else 0.0 for region in params["regions"]],
    ]


def row(customer_id, age=40.0, region="north", plan="basic", spend=50.0, tenure=12, hour=12,
        churned=0):
    return {"customer_id": customer_id, "age": age, "region": region, "plan": plan,
            "monthly_spend": spend, "tenure_months": tenure, "signup_hour": hour,
            "churned": churned}


def dataset():
    path = Path(os.environ.get("LAB_DIR", ".")) / "starter" / "customers.csv"
    if not path.is_file():
        path = workspace() / "customers.csv"
    with path.open(newline="", encoding="utf-8") as f:
        return [ref_parse(r) for r in csv.DictReader(f)]


# --------------------------------------------------------------------------- checks


def check_clean():
    module = load()
    rows = [
        row("C1", age=34.0, region=" North", plan="Premium"),
        row("C2", age=0.0, region="south", plan=" BASIC"),
        row("C1", age=34.0, region=" North", plan="Premium"),
        row("C3", age=150.0, region="WEST ", plan="standard"),
        row("C4", age=None, region="east", plan="basic"),
        row("C5", age=18.0, region="north", plan="basic"),
        row("C6", age=100.0, region="north", plan="basic"),
    ]
    result = call(module.clean, rows)
    expect(isinstance(result, list), "clean() should return a list of rows")
    ids = [r["customer_id"] for r in result]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    expect(not duplicates, f"clean() kept {len(ids)} rows; customer {', '.join(duplicates)} appears "
                           "more than once. Keep only the first row of each customer_id (TODO 1)")
    expect(ids == ["C1", "C2", "C3", "C4", "C5", "C6"],
           f"clean() returned customers {ids}; expected C1 to C6 in their original order")
    regions = [r["region"] for r in result]
    expect(regions == ["north", "south", "west", "east", "north", "north"],
           f"Regions after clean(): {regions}. Strip spaces and lower-case them (TODO 1)")
    plans = [r["plan"] for r in result]
    expect(plans == ["premium", "basic", "standard", "basic", "basic", "basic"],
           f"Plans after clean(): {plans}. Strip spaces and lower-case them (TODO 1)")
    ages = [r["age"] for r in result]
    expect(ages[1] is None and ages[2] is None,
           f"Ages 0 and 150 should become None (a data entry error, not a real age); got {ages[1]!r} "
           f"and {ages[2]!r} (TODO 1)")
    expect(ages[0] == 34.0 and ages[4] == 18.0 and ages[5] == 100.0 and ages[3] is None,
           f"Valid ages (34, 18 and 100) must stay as they are, and a missing age stays None; got {ages}")
    print("clean() fixes spellings and impossible ages and keeps the first row of each customer")


def check_fit():
    module = load()
    train = [
        row("A", age=30.0, spend=10.0, tenure=6, region="north"),
        row("B", age=None, spend=20.0, tenure=12, region="south"),
        row("C", age=50.0, spend=None, tenure=24, region="north"),
        row("D", age=41.0, spend=30.0, tenure=3, region="east"),
        row("E", age=29.0, spend=40.0, tenure=48, region="north"),
        row("F", age=63.0, spend=55.0, tenure=36, region="south"),
        row("G", age=38.0, spend=60.0, tenure=18, region="north"),
        row("H", age=45.0, spend=75.0, tenure=60, region="east"),
        row("I", age=52.0, spend=90.0, tenure=9, region="north"),
        row("J", age=33.0, spend=4000.0, tenure=30, region="south"),
    ]
    params = call(module.fit, copy.deepcopy(train))
    expect(isinstance(params, dict), "fit() should return a dict of statistics")
    variants = fit_variants(train)
    if any(matches(params, v) for v in variants):
        print("fit() learns medians, the 1.5 x IQR spend cap and the scaling statistics")
        return
    expected = variants[0]
    cap = params.get("spend_cap")
    expect(cap is not None and math.isfinite(float(cap)),
           f"spend_cap is {cap}; compute the upper fence q3 + 1.5 * (q3 - q1) of the training "
           f"spends (expected {expected['spend_cap']:.4f}) (TODO 3)")
    expect(any(close(cap, v["spend_cap"], 1e-4) for v in variants),
           f"spend_cap is {cap}; expected {expected['spend_cap']:.4f}, the upper fence "
           "q3 + 1.5 * (q3 - q1) with q1, _, q3 = statistics.quantiles(spends, n=4) (TODO 3)")
    mean = params.get("log_spend_mean")
    std = params.get("log_spend_std")
    expect((mean, std) != (0.0, 1.0),
           "log_spend_mean and log_spend_std still hold the placeholders 0 and 1 (TODO 3)")
    if any(close(mean, v["log_spend_mean"], 1e-4) for v in fit_variants(train, impute=False)):
        fail("log_spend_mean skips the rows without a spend. Impute them with the median first, "
             "exactly as transform() will (TODO 3)")
    if any(close(mean, v["log_spend_mean"], 1e-4) for v in fit_variants(train, cap=False)):
        fail("log_spend_mean is computed before capping. Cap each spend at spend_cap, then take "
             "log1p, exactly as transform() will (TODO 3)")
    for key, value in expected.items():
        got = params.get(key)
        ok = got == value if key == "regions" else any(close(got, v[key], 1e-4) for v in variants)
        expect(ok, f"{key} is {got!r}; expected {value!r} (TODO 3)")
    fail("fit() returned unexpected statistics")


PARAMS = {"age_median": 40.0, "spend_median": 50.0, "spend_cap": 200.0, "log_spend_mean": 4.0,
          "log_spend_std": 0.5, "tenure_mean": 30.0, "tenure_std": 10.0,
          "regions": ["east", "north", "south"]}


def check_transform():
    module = load()
    cases = [
        ("a customer with a missing age and spend",
         row("T1", age=None, spend=None, tenure=40, plan="standard", hour=6, region="north")),
        ("a customer with a huge spend and an unseen region",
         row("T2", age=25.0, spend=5000.0, tenure=30, plan="premium", hour=0, region="central")),
        ("a typical customer",
         row("T3", age=60.0, spend=20.0, tenure=10, plan="basic", hour=18, region="east")),
    ]
    names = feature_names(PARAMS)
    for description, case in cases:
        got = call(module.transform, dict(case), copy.deepcopy(PARAMS))
        expected = ref_transform(case, PARAMS)
        expect(len(got) == len(expected),
               f"transform() returned {len(got)} features for {description}; expected "
               f"{len(expected)}: {', '.join(names)}")
        for name, g, e in zip(names, got, expected, strict=True):
            if close(g, e):
                continue
            hint = ""
            if name == "age_missing":
                hint = " Set it to 1.0 when the age was missing (TODO 4)."
            elif name == "spend_log_z":
                raw = case["monthly_spend"]
                if raw is not None and close(g, math.log1p(raw)):
                    hint = " Cap the spend and standardize log1p(spend) with the training mean and standard deviation (TODO 4)."
                elif raw is not None and raw > PARAMS["spend_cap"] and close(
                        g, (math.log1p(raw) - PARAMS["log_spend_mean"]) / PARAMS["log_spend_std"]):
                    hint = " Cap the spend at params['spend_cap'] before the log (TODO 4)."
                elif raw is None:
                    hint = " A missing spend should be imputed with params['spend_median'], not 0 (TODO 4)."
                else:
                    hint = " Impute, cap, log1p, then (x - log_spend_mean) / log_spend_std (TODO 4)."
            fail(f"For {description}, {name} is {g!r}; expected {e:.6f}.{hint}")
    print("transform() imputes, flags missing ages, caps, logs, scales and encodes each row")


def check_csv():
    module = load()
    rows = [row("R1", churned=1, region="north"), row("R2", churned=0, spend=None, region="south")]
    text = call(module.to_csv, copy.deepcopy(rows), copy.deepcopy(PARAMS))
    lines = [line for line in text.splitlines() if line.strip()]
    expect(lines, "to_csv() returned no lines")
    first = lines[0].split(",")[0].strip()
    expect(first in ("0", "1"),
           f"The first line starts with {first!r}. Built-in algorithms expect no header row and the "
           "label (0 or 1) in the first column (TODO 5)")
    expect(len(lines) == 2, f"to_csv() wrote {len(lines)} lines for 2 rows; write one line per row "
                            "and no header (TODO 5)")
    for line, case in zip(lines, rows, strict=True):
        cells = next(csv.reader([line]))
        expect(cells[0].strip() == str(case["churned"]),
               f"The first column should be the label {case['churned']}; the line is {line!r} (TODO 5)")
        features = call(module.transform, dict(case), copy.deepcopy(PARAMS))
        expect(len(cells) == 1 + len(features),
               f"Each line should hold the label and {len(features)} features; got {len(cells)} "
               "columns (TODO 5)")
        values = [float(c) for c in cells[1:]]
        expect(all(close(v, f, 1e-4) for v, f in zip(values, features, strict=True)),
               "The feature columns should hold transform()'s values, in order (TODO 5)")
    print("to_csv() writes the label first and no header, the CSV layout built-in algorithms expect")


def read_object(s3, key, todo):
    try:
        return s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode()
    except s3.exceptions.NoSuchKey:
        fail(f"s3://{BUCKET}/{key} not found. {todo}")


def check_output():
    s3 = aws("s3")
    names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
    expect(BUCKET in names, f"Bucket {BUCKET} not found. Click **Run preparation**.")
    train_text = read_object(s3, f"{PREFIX}/train/train.csv", "Click **Run preparation**.")
    validation_text = read_object(s3, f"{PREFIX}/validation/validation.csv",
                                  "Upload the validation channel too (TODO 6), then run again.")
    document = json.loads(read_object(s3, f"{PREFIX}/preprocessing.json",
                                      "Upload the statistics too (TODO 6), then run again."))
    expect(isinstance(document, dict) and "params" in document and "features" in document,
           'preprocessing.json should be {"params": ..., "features": ...} (TODO 6)')

    rows = ref_clean(dataset())
    train, validation = ref_split(rows)
    params = document["params"]
    if not any(matches(params, v) for v in fit_variants(train)):
        if any(matches(params, v) for v in fit_variants(rows)):
            fail("The statistics in preprocessing.json were learned from all rows, including the "
                 "validation rows. Fit on the training split only (TODO 2), then run again.")
        fail("The statistics in preprocessing.json don't match the training split. Finish TODOs 1 "
             "to 4, then click **Run preparation** again.")
    expect(document["features"] == feature_names(params),
           f"features in preprocessing.json should be {feature_names(params)}")

    for label, text, expected_rows in (("train", train_text, train),
                                       ("validation", validation_text, validation)):
        lines = [line for line in text.splitlines() if line.strip()]
        expect(lines and lines[0].split(",")[0] in ("0", "1"),
               f"{label}.csv should start with a label, not a header row (TODO 5)")
        expect(len(lines) == len(expected_rows),
               f"{label}.csv has {len(lines)} rows; expected {len(expected_rows)} unique customers. "
               "Were the duplicates removed before the split (TODO 1)?")
        for line, case in zip(lines, expected_rows, strict=True):
            cells = [float(c) for c in line.split(",")]
            expected = [case["churned"], *ref_transform(case, params)]
            expect(len(cells) == len(expected) and all(
                close(c, e, 1e-4) for c, e in zip(cells, expected, strict=False)),
                f"{label}.csv row for {case['customer_id']} doesn't match the expected features "
                f"{[round(e, 4) for e in expected]}; got {line!r}. Run prepare.py again after the TODOs.")
    print(f"{len(train)} training and {len(validation)} validation rows in the built-in algorithm "
          f"CSV format, and the training-only statistics, are in s3://{BUCKET}/{PREFIX}/")


{"clean": check_clean, "fit": check_fit, "transform": check_transform, "csv": check_csv,
 "output": check_output}[step]()
