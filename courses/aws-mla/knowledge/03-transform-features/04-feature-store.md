---
title: SageMaker Feature Store
minutes: 25
objectives:
  - Explain feature groups, record identifiers, event times, and the online and offline stores
  - Ingest features in streaming and batch modes
  - Build point-in-time-correct training datasets from the offline store
  - Decide when a feature store is worth adopting
key_points:
  - "A feature group is a set of features about one entity, with a record identifier (which entity) and an event time (when the values were true)"
  - "The online store keeps the latest record per identifier for millisecond reads at inference (GetRecord, BatchGetRecord); TTL can expire old records"
  - "The offline store appends every record to S3 (Parquet or Apache Iceberg) and registers a Glue table, so Athena or Spark can query the full history"
  - "Ingest with PutRecord for streams, or in batch with the SageMaker SDK, the Spark connector or a Data Wrangler export; one write updates both stores"
  - "Point-in-time joins pick, for each label, the latest feature values recorded before the label's time, which prevents leaking the future into training"
pretest: [fe-online-offline, fe-point-in-time]
---

Feature engineering code tends to multiply: one version in the training notebook, another in
the batch scoring job, a third in the real-time service, each slightly different. A **feature
store** computes features once, keeps their history, and serves the same values for training
and inference. SageMaker Feature Store is the SageMaker AI implementation.

```mermaid
flowchart LR
  B[Batch pipelines:<br/>Glue, EMR, Processing] -- ingest --> FG[Feature group]
  S[Streaming:<br/>Flink, Lambda] -- PutRecord --> FG
  FG --> ON[(Online store:<br/>latest value per ID)]
  FG --> OFF[(Offline store:<br/>full history in S3)]
  ON -- GetRecord, ms latency --> INF[Real-time inference]
  OFF -- Athena, Spark --> TR[Training datasets]
```

## Feature groups

A **feature group** is a table of features describing one kind of entity: customers, cards,
products, devices. Each feature group defines:

- **feature definitions:** names and types (integral, fractional, string);
- a **record identifier** feature: which entity a record describes, such as `customer_id`;
- an **event time** feature: when these values were true, as a timestamp;
- an **online store**, an **offline store**, or both.

```python
from sagemaker.feature_store.feature_group import FeatureGroup

customers = FeatureGroup(name="customers", sagemaker_session=session)
customers.load_feature_definitions(data_frame=df)       # infer types from a DataFrame
customers.create(
    s3_uri="s3://acme-ml-features/offline",             # offline store location
    record_identifier_name="customer_id",
    event_time_feature_name="event_time",
    role_arn=role,
    enable_online_store=True,
)
customers.ingest(data_frame=df, max_workers=4, wait=True)
```

## The online store

The online store keeps **only the latest record per record identifier** and answers in
milliseconds. A real-time inference service calls `GetRecord` (or `BatchGetRecord` for several
entities) to fetch the features it needs, adds the request's own fields, and calls the model.

- **Standard** storage suits most workloads; an **in-memory** tier is available for the lowest
  latency.
- A **time to live (TTL)** duration expires records after a set time, so stale features do not
  linger.
- Encrypt with an AWS KMS key; reach it privately through VPC endpoints.

## The offline store

Every ingested record is also **appended** to the offline store in S3, partitioned by time, as
Parquet or as Apache Iceberg tables. Feature Store registers a table in the **AWS Glue Data
Catalog**, so Athena, Spark on EMR or Glue, and Data Wrangler can query the full history. Each
row also carries write-time metadata and a deletion flag. Records appear in the offline store a
few minutes after ingestion.

```card
id: fe-c-online-offline
front: What is the difference between the Feature Store online and offline stores?
back: The online store keeps the latest record per identifier for millisecond reads at inference; the offline store appends every record to S3 with a Glue table, for training queries over history.
```

## Ingestion

| Mode | How | Typical source |
|---|---|---|
| Streaming | `PutRecord` API for each record | Managed Service for Apache Flink, Lambda consumers, applications |
| Batch | `FeatureGroup.ingest()` in the SageMaker Python SDK, the Feature Store Spark connector | Glue or EMR jobs, Processing jobs, SageMaker Pipelines |
| Visual | Export a Data Wrangler flow to a Feature Store ingestion job | Data Wrangler |

A single write goes to both stores when both are enabled.

## Point-in-time correctness

Training labels happen at specific times: a customer churned on 14 March, a transaction was
reported as fraud on 2 June. The features for each training example must be the values **known
at that time**, not today's. Otherwise the model learns from the future and looks better offline
than it can be in production.

| Label event | Feature records for customer 42 | Correct value to join |
|---|---|---|
| Churned on 14 March | `orders_90d = 12` (1 Feb), `= 3` (10 Mar), `= 0` (1 Apr) | `3`, the latest record before 14 March |

The offline store keeps every version with its event time, so you can build this join with an
Athena query (latest record per identifier where event time ≤ label time) or with the SDK's
dataset builder, which supports point-in-time-accurate joins between a label DataFrame and one
or more feature groups.

```question
id: fe-q-pit
prompt: You join last year's churn labels to the customers feature group by taking the latest record for each customer, regardless of time. Validation AUC is 0.97, but the model performs much worse in production. What is the most likely cause?
choices:
  - text: The join used feature values recorded after the churn events, leaking future information
    correct: true
  - text: The online store was not enabled
    why: Training reads the offline store; the online store doesn't affect training data.
  - text: The model is underfitting
    why: Underfitting gives poor validation scores, not inflated ones.
  - text: The offline store uses Parquet
explanation: Features such as "orders in the last 90 days" collapse to zero after a customer churns. Taking today's values makes churn trivially predictable in training and useless in production. Join as of each label's time.
```

## Sharing and governance

Feature groups can be discovered and searched by name, description and tags; shared with other
accounts through AWS Resource Access Manager; secured with IAM and KMS; and tracked with lineage
from the data that produced them to the models that used them. Reuse is a large part of the
value: a well-built `customers` feature group serves churn, upsell and fraud models alike.

## When is a feature store worth it?

Use one when:

- the same features serve **real-time inference** and **training** (avoiding skew);
- several models or teams **reuse** features;
- you need **point-in-time** training sets from changing entity data;
- features must be **governed** and discoverable.

Skip it for a single batch model whose features are computed in one pipeline: versioned Parquet
in S3 is simpler.

:::note About the labs
The local AWS emulator does not implement SageMaker Feature Store, so this module has no Feature
Store lab. The cleaning and feature engineering lab produces the same kind of versioned feature
files in S3.
:::

```reflect
prompt: Explain to a teammate why "just use the latest features for every customer" produces a misleading training set for a churn model, and how the offline store helps.
answer: The latest values describe customers after their churn (no orders, no logins), so the model learns patterns that only exist after the outcome. The offline store keeps every record with its event time, so you can join each label with the feature values that were current just before the label's time, reproducing what the model would have seen in production.
```
