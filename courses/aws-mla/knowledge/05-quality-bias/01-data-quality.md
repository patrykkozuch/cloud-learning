---
title: Validating data quality
minutes: 25
objectives:
  - Name the dimensions of data quality and turn them into testable rules
  - Write AWS Glue Data Quality rules in DQDL and run them on tables and inside ETL jobs
  - Profile and validate data with Glue DataBrew and the Data Wrangler quality report
  - Stop a pipeline, quarantine bad records and alert when quality fails
key_points:
  - "Quality dimensions: completeness, validity (types, ranges, formats), uniqueness, consistency, accuracy and freshness"
  - "AWS Glue Data Quality evaluates DQDL rulesets on Data Catalog tables (at rest) or inside Glue ETL jobs (in transit), recommends rules from a profile, and can detect anomalies"
  - "Typical DQDL rules: IsComplete, Completeness > 0.99, IsUnique, ColumnValues between / in, RowCount, DataFreshness, CustomSql"
  - "DataBrew profile jobs give column statistics without code and evaluate data quality rulesets; Data Wrangler's report flags missing values, duplicates, outliers and target leakage"
  - "Act on failures: fail the job before bad data reaches the curated zone, route failing rows to quarantine, publish results to CloudWatch and EventBridge"
pretest: [dq-glue-dq-etl, dq-dimensions]
labs: [data-lake]
---

A model trained on broken data fails quietly: it trains, it evaluates, it deploys, and it is
wrong. Data quality checks are the unit tests of an ML pipeline. They belong at every boundary
where data enters or moves: ingestion, curation, feature computation and before training.

## What "quality" means

| Dimension | Question | Example rule |
|---|---|---|
| Completeness | Are required values present? | `customer_id` is never null; `income` is at least 95% complete |
| Validity | Do values have the right type, range and format? | `age` between 0 and 120; `email` matches a pattern; `plan` in a known list |
| Uniqueness | Are keys unique? | `order_id` is unique |
| Consistency | Do related values agree, across columns and tables? | `end_date` ≥ `start_date`; every `customer_id` exists in the customers table |
| Accuracy | Do values reflect reality? | Spot checks against a trusted source |
| Freshness | Is the data recent enough? | The newest `updated_at` is less than 24 hours old |
| Volume and distribution | Is the amount and shape of data as expected? | Row count within 20% of yesterday's; mean of `amount` stable |

## AWS Glue Data Quality

Glue Data Quality evaluates rules written in the **Data Quality Definition Language (DQDL)**.
It is built on the open-source Deequ library and runs serverlessly.

```
Rules = [
    IsComplete "customer_id",
    IsUnique "customer_id",
    Completeness "income" > 0.95,
    ColumnValues "age" between 0 and 120,
    ColumnValues "plan" in ["basic", "pro", "enterprise"],
    RowCount between 50000 and 500000,
    DataFreshness "updated_at" <= 24 hours,
    CustomSql "select count(*) from primary where end_date < start_date" = 0
]
```

Two places to run it:

- **At rest,** on a table in the Glue Data Catalog: on demand or on a schedule, with results
  stored and charted over time.
- **In transit,** inside a Glue ETL job with the *Evaluate Data Quality* transform: the job can
  **fail** before writing, **publish** results, or add per-row outcomes so that failing rows can be
  **routed to a quarantine** location while good rows continue.

It also **recommends** a starting ruleset from a profile of the data, and can **detect
anomalies** by learning the normal range of statistics (row counts, means, distinct values) over
past runs and flagging unusual ones. Results are published to Amazon CloudWatch and Amazon
EventBridge, so failures can page someone or stop a pipeline.

```question
id: dq-q-quarantine
prompt: A Glue ETL job should keep loading the rows that pass quality rules, but put the rows that fail into a separate S3 prefix for review instead of failing the whole job. What should you use?
choices:
  - text: The Evaluate Data Quality transform with row-level results, then a filter that writes failing rows to a quarantine prefix
    correct: true
  - text: A Glue crawler with a schedule
    why: Crawlers update schemas; they don't evaluate rows.
  - text: Glue job bookmarks
    why: Bookmarks track processed data, not quality.
  - text: An S3 Lifecycle rule
explanation: Row-level outcomes let one job both enforce quality and keep the pipeline moving, with bad records kept for investigation.
```

## Glue DataBrew and Data Wrangler

**DataBrew profile jobs** compute statistics for every column (count, missing values,
distinct values, min, max, mean, distribution, outliers, correlations) and show them visually.
**Data quality rulesets** in DataBrew attach rules with thresholds to a dataset, and profile
jobs validate them on every run. It is the no-code path for analysts.

**SageMaker Data Wrangler's Data Quality and Insights report** is the ML-focused view:
missing values, duplicate rows, outliers, feature correlations, class balance of the target,
and a **target leakage** check that flags features suspiciously predictive of the label
(often a sign that a feature is only known after the outcome).

```card
id: dq-c-target-leakage
front: What does a target leakage check look for?
back: Features that are suspiciously predictive of the label, often because they are only known after the outcome (for example "cancellation date" in a churn model).
```

## Where checks belong in an ML pipeline

```mermaid
flowchart LR
  I[Ingest] --> Q1{Raw checks:<br/>schema, volume,<br/>freshness}
  Q1 -- pass --> C[Curate] --> Q2{Curated checks:<br/>completeness, validity,<br/>uniqueness}
  Q2 -- pass --> F[Features] --> Q3{Feature checks:<br/>distributions vs<br/>baseline}
  Q3 -- pass --> T[Train]
  Q1 -- fail --> X[Quarantine + alert]
  Q2 -- fail --> X
  Q3 -- fail --> X
```

- At **ingestion**: schema, volume and freshness. Catch broken exports early.
- After **curation**: completeness, validity, uniqueness, consistency.
- Before **training**: feature distributions against a baseline from the last good run, so a
  silent upstream change (a unit switched from dollars to cents) cannot reach the model.
- In **production**: the same idea continues as data quality monitoring of endpoint traffic
  (SageMaker Model Monitor, covered in the monitoring module).

```question
id: dq-q-unit-change
prompt: An upstream team starts sending prices in cents instead of dollars. Every value is still a valid positive number. Which check is most likely to catch this before retraining?
choices:
  - text: A distribution check that compares statistics such as the mean and maximum of price with a baseline from previous runs (for example Glue Data Quality anomaly detection)
    correct: true
  - text: An IsComplete rule on the price column
    why: No values are missing.
  - text: An IsUnique rule on the price column
  - text: A schema check
    why: The column name and type are unchanged.
explanation: Validity rules pass when values are plausible one by one. Comparing distributions with a baseline catches shifts in scale and shape.
```

```reflect
prompt: Pick a dataset you know. Write five data quality rules for it, at least one each for completeness, validity, uniqueness and freshness, and say what the pipeline should do when each fails.
answer: "Example for orders: IsComplete \"order_id\" and IsUnique \"order_id\" (fail the job: keys are broken); ColumnValues \"amount\" > 0 (quarantine failing rows and continue); ColumnValues \"currency\" in [\"EUR\", \"USD\"] (quarantine); DataFreshness \"created_at\" <= 24 hours (fail and alert: the export is stale); RowCount within 20% of the 7-day average (alert and stop training until someone confirms the change)."
```
