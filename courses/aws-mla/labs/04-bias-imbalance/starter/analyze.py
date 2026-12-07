"""Measure pre-training bias in the loan applications, then split and rebalance them.

Writes a bias report (CI, DPL and CDD, the formulas SageMaker Clarify uses) and the
train, validation and test splits to S3.
"""

import csv
import io
import json
import random

import boto3

BUCKET = "ml-bias-reports"
PREFIX = "loans"
FACET, FACET_D = "gender", "female"  # facet d: the group that may be disadvantaged
LABEL = "approved"  # 1 is the favorable outcome
GROUP = "product"  # group variable for conditional demographic disparity


def read_rows(path: str = "applications.csv") -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [dict(row, approved=int(row["approved"])) for row in csv.DictReader(f)]


def bias_metrics(rows: list[dict]) -> dict:
    """Class imbalance (CI) and difference in proportions of labels (DPL)."""
    # TODO 1: facet d is every row whose FACET column equals FACET_D; facet a is everyone else.
    #   CI  = (n_a - n_d) / (n_a + n_d)   n = number of rows in each facet
    #   DPL = q_a - q_d                   q = share of the facet's rows with LABEL == 1
    return {"CI": 0.0, "DPL": 0.0}


def demographic_disparity(rows: list[dict]) -> float:
    """DD = share of facet d among rejections minus its share among acceptances."""
    # TODO 2a: DD = n_d(0) / n(0) - n_d(1) / n(1), where n(0) counts the rejected rows (LABEL 0),
    # n_d(0) the rejected rows of facet d, and n(1) and n_d(1) the same for accepted rows.
    # Treat a share as 0.0 when there are no rejected (or no accepted) rows.
    return 0.0


def cdd(rows: list[dict]) -> float:
    """Conditional demographic disparity: DD per group, weighted by group size."""
    # TODO 2b: group the rows by their GROUP column (the loan product). CDD is the average of
    # each group's demographic_disparity(), weighted by the group's number of rows:
    #   CDD = sum(n_i * DD_i) / n
    return 0.0


def stratified_split(rows: list[dict], fractions=(0.70, 0.15, 0.15), seed: int = 42):
    """Train, validation and test sets that each keep the overall share of each label."""
    # TODO 3: this cuts the file by position, so the splits get whatever label mix that part of
    # the file has. Stratify instead: for each label value, shuffle that label's rows with
    # random.Random(seed), then send the first 70% to train, the next 15% to validation and the
    # rest to test (round() the cut points). Shuffle each split at the end.
    first = round(len(rows) * fractions[0])
    second = first + round(len(rows) * fractions[1])
    return rows[:first], rows[first:second], rows[second:]


def oversample(train: list[dict], seed: int = 7) -> list[dict]:
    """Add copies of random positive rows until the classes are the same size."""
    # TODO 4a: random oversampling. Keep every row of train, and add copies of randomly chosen
    # positive rows (rng.choice with random.Random(seed)) until there are as many positives as
    # negatives. Return a new list; don't change train.
    return list(train)


def scale_pos_weight(train: list[dict]) -> float:
    """The class-weight alternative to resampling: negatives / positives (XGBoost)."""
    # TODO 4b: return the number of negative rows divided by the number of positive rows.
    return 1.0


def to_csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode()


def main() -> None:
    rows = read_rows()
    report = {
        "facet": FACET,
        "facet_d": FACET_D,
        "label": LABEL,
        "group_variable": GROUP,
        "pre_training_bias": {**bias_metrics(rows), "DD": demographic_disparity(rows),
                              "CDD": cdd(rows)},
    }

    # TODO 5: oversampling before the split copies the same applications into training and
    # test, and gives validation and test a class mix production will never see. Split the
    # original rows first, compute scale_pos_weight on the training split, and oversample only
    # the training split.
    balanced_rows = oversample(rows)
    balanced, validation, test = stratified_split(balanced_rows)
    report["class_balance"] = {
        "positive_rate": sum(r[LABEL] for r in rows) / len(rows),
        "scale_pos_weight": scale_pos_weight(balanced),
    }

    s3 = boto3.client("s3")
    if BUCKET not in [b["Name"] for b in s3.list_buckets().get("Buckets", [])]:
        s3.create_bucket(Bucket=BUCKET)
    s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}/report.json",
                  Body=json.dumps(report, indent=2).encode(), ContentType="application/json")
    for name, split in (("train", balanced), ("validation", validation), ("test", test)):
        s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}/{name}.csv", Body=to_csv(split),
                      ContentType="text/csv")

    print(json.dumps(report, indent=2))
    for name, split in (("train", balanced), ("validation", validation), ("test", test)):
        positives = sum(r[LABEL] for r in split)
        print(f"{name}: {len(split)} rows, {positives / len(split):.1%} approved")


if __name__ == "__main__":
    main()
