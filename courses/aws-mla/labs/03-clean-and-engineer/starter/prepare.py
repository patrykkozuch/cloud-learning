"""Prepare the churn dataset for a SageMaker AI built-in algorithm.

Reads customers.csv, cleans it, splits it, learns preprocessing statistics from the training
rows only, transforms both splits and uploads CSV files (label first, no header) and the
statistics to S3, so production can apply exactly the same preprocessing.
"""

import csv
import hashlib
import io
import json
import math
import statistics

import boto3

BUCKET = "ml-feature-prep"
PREFIX = "churn"
PLANS = {"basic": 0, "standard": 1, "premium": 2}  # ordered categories: ordinal encoding


def parse(row: dict) -> dict:
    """Convert one CSV row (all strings) to typed values; blanks become None."""

    def number(text: str, kind=float):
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


def read_rows(path: str = "customers.csv") -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [parse(row) for row in csv.DictReader(f)]


def clean(rows: list[dict]) -> list[dict]:
    """Fix inconsistent spellings, treat impossible ages as missing and drop duplicate customers."""
    # TODO 1: the export is messy. Return the rows so that:
    #   - region and plan are stripped of spaces and lower-cased (" North" -> "north"),
    #   - an age outside 18-100 (a data entry error such as 0 or 999) becomes None,
    #   - only the first row of each customer_id is kept (the export ran twice for some customers).
    # Keep the original order.
    return list(rows)


def split(rows: list[dict], validation_percent: int = 20) -> tuple[list[dict], list[dict]]:
    """Assign each customer to train or validation by a stable hash of its ID."""
    train, validation = [], []
    for row in rows:
        bucket = int(hashlib.sha256(row["customer_id"].encode()).hexdigest(), 16) % 100
        (validation if bucket < validation_percent else train).append(row)
    return train, validation


def fit(train: list[dict]) -> dict:
    """Learn every preprocessing statistic from the training rows."""
    ages = [r["age"] for r in train if r["age"] is not None]
    spends = [r["monthly_spend"] for r in train if r["monthly_spend"] is not None]
    spend_median = statistics.median(spends)

    # TODO 3: monthly_spend has a long right tail and a few huge values.
    #   - spend_cap: the upper fence of the 1.5 x IQR rule, q3 + 1.5 * (q3 - q1), with
    #     q1, _, q3 = statistics.quantiles(spends, n=4)
    #   - log_spend_mean and log_spend_std: the mean (statistics.fmean) and population standard
    #     deviation (statistics.pstdev) of log1p(spend) over ALL training rows, after the same
    #     steps transform() applies: impute a missing spend with spend_median, then cap it.
    spend_cap = math.inf
    log_spend_mean, log_spend_std = 0.0, 1.0

    tenures = [r["tenure_months"] for r in train]
    return {
        "age_median": statistics.median(ages),
        "spend_median": spend_median,
        "spend_cap": spend_cap,
        "log_spend_mean": log_spend_mean,
        "log_spend_std": log_spend_std,
        "tenure_mean": statistics.fmean(tenures),
        "tenure_std": statistics.pstdev(tenures),
        "regions": sorted({r["region"] for r in train}),
    }


def feature_names(params: dict) -> list[str]:
    base = ["age", "age_missing", "spend_log_z", "tenure_z", "plan", "hour_sin", "hour_cos"]
    return base + [f"region_{region}" for region in params["regions"]]


def transform(row: dict, params: dict) -> list[float]:
    """Turn one cleaned row into the feature vector described by feature_names()."""
    age_missing = row["age"] is None
    age = params["age_median"] if age_missing else row["age"]

    # TODO 4: a missing spend is not zero spend. Impute it with params["spend_median"], cap it at
    # params["spend_cap"], take log1p, then standardize with params["log_spend_mean"] and
    # params["log_spend_std"]. Also set the age_missing feature below to 1.0 when the age was
    # missing (models can learn from the fact that a value is missing).
    spend = row["monthly_spend"] or 0.0
    spend_log_z = math.log1p(spend)

    tenure_z = (row["tenure_months"] - params["tenure_mean"]) / params["tenure_std"]

    angle = 2 * math.pi * row["signup_hour"] / 24  # 23:00 and 00:00 end up close together
    regions = [1.0 if row["region"] == region else 0.0 for region in params["regions"]]

    return [
        age,
        0.0,  # age_missing (TODO 4)
        spend_log_z,
        tenure_z,
        float(PLANS[row["plan"]]),
        math.sin(angle),
        math.cos(angle),
        *regions,
    ]


def to_csv(rows: list[dict], params: dict) -> str:
    """CSV for SageMaker AI built-in algorithms."""
    # TODO 5: SageMaker AI built-in algorithms such as XGBoost and Linear Learner read CSV with
    # the label in the FIRST column and NO header row. Fix the layout below.
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([*feature_names(params), "churned"])
    for row in rows:
        writer.writerow([*(round(value, 6) for value in transform(row, params)), row["churned"]])
    return buffer.getvalue()


def upload(s3, train_csv: str, validation_csv: str, params: dict) -> None:
    """One S3 prefix per channel, plus the statistics that production must reuse."""
    s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}/train/train.csv", Body=train_csv.encode(),
                  ContentType="text/csv")
    # TODO 6: a training job reads each channel from its own S3 prefix. Upload validation_csv to
    # f"{PREFIX}/validation/validation.csv". Then upload the statistics, so the inference code can
    # apply the same preprocessing: a JSON document {"params": params, "features":
    # feature_names(params)} at f"{PREFIX}/preprocessing.json".


def ensure_bucket(s3) -> None:
    if BUCKET not in [b["Name"] for b in s3.list_buckets().get("Buckets", [])]:
        s3.create_bucket(Bucket=BUCKET)


def main() -> None:
    rows = clean(read_rows())
    train, validation = split(rows)
    # TODO 2: this fits the statistics on every row, so validation rows leak into the medians,
    # caps and scaling. Fit on the training rows only.
    params = fit(rows)
    s3 = boto3.client("s3")
    ensure_bucket(s3)
    upload(s3, to_csv(train, params), to_csv(validation, params), params)
    print(f"{len(rows)} customers: {len(train)} for training, {len(validation)} for validation")
    print(f"{len(feature_names(params))} features: {', '.join(feature_names(params))}")
    print(f"Uploaded to s3://{BUCKET}/{PREFIX}/")


if __name__ == "__main__":
    main()
