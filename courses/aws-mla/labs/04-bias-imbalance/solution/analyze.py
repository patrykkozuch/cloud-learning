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
    facet_d = [r for r in rows if r[FACET] == FACET_D]
    facet_a = [r for r in rows if r[FACET] != FACET_D]
    n_a, n_d = len(facet_a), len(facet_d)
    q_a = sum(r[LABEL] for r in facet_a) / n_a
    q_d = sum(r[LABEL] for r in facet_d) / n_d
    return {"CI": (n_a - n_d) / (n_a + n_d), "DPL": q_a - q_d}


def demographic_disparity(rows: list[dict]) -> float:
    """DD = share of facet d among rejections minus its share among acceptances."""
    rejected = [r for r in rows if r[LABEL] == 0]
    accepted = [r for r in rows if r[LABEL] == 1]

    def share(group: list[dict]) -> float:
        return sum(r[FACET] == FACET_D for r in group) / len(group) if group else 0.0

    return share(rejected) - share(accepted)


def cdd(rows: list[dict]) -> float:
    """Conditional demographic disparity: DD per group, weighted by group size."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row[GROUP], []).append(row)
    return sum(len(group) * demographic_disparity(group) for group in groups.values()) / len(rows)


def stratified_split(rows: list[dict], fractions=(0.70, 0.15, 0.15), seed: int = 42):
    """Train, validation and test sets that each keep the overall share of each label."""
    rng = random.Random(seed)
    train, validation, test = [], [], []
    for value in sorted({r[LABEL] for r in rows}):
        group = [r for r in rows if r[LABEL] == value]
        rng.shuffle(group)
        first = round(len(group) * fractions[0])
        second = first + round(len(group) * fractions[1])
        train += group[:first]
        validation += group[first:second]
        test += group[second:]
    for split in (train, validation, test):
        rng.shuffle(split)
    return train, validation, test


def oversample(train: list[dict], seed: int = 7) -> list[dict]:
    """Add copies of random positive rows until the classes are the same size."""
    rng = random.Random(seed)
    positives = [r for r in train if r[LABEL] == 1]
    negatives = len(train) - len(positives)
    extra = [dict(rng.choice(positives)) for _ in range(negatives - len(positives))]
    balanced = train + extra
    rng.shuffle(balanced)
    return balanced


def scale_pos_weight(train: list[dict]) -> float:
    """The class-weight alternative to resampling: negatives / positives (XGBoost)."""
    positives = sum(r[LABEL] for r in train)
    return (len(train) - positives) / positives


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

    train, validation, test = stratified_split(rows)
    report["class_balance"] = {
        "positive_rate": sum(r[LABEL] for r in rows) / len(rows),
        "scale_pos_weight": scale_pos_weight(train),
    }
    balanced = oversample(train)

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
