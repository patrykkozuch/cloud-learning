---
title: Choosing a transformation tool
minutes: 25
objectives:
  - Describe what SageMaker Data Wrangler, AWS Glue DataBrew, AWS Glue ETL, Amazon EMR, SageMaker Processing and Lambda each do best
  - Choose a tool from the persona, the data volume, the latency and the operational effort a scenario describes
  - Prevent training-serving skew by reusing the same transformation code at inference
key_points:
  - "Data Wrangler (in SageMaker Canvas): visual ML data prep with 300+ transforms, custom PySpark/pandas/SQL steps, a data quality and insights report, and export to Processing jobs, Pipelines, Feature Store or code"
  - "Glue DataBrew: no-code visual preparation for analysts with 250+ transforms, reusable recipes, scheduled jobs, profiling and data quality rules"
  - "AWS Glue ETL: serverless Spark (and Python shell) jobs with job bookmarks, triggers, FindMatches and streaming; Amazon EMR: full control of Spark, Hive and Presto on EC2, EKS or serverless"
  - "SageMaker Processing: run any preprocessing or evaluation container (scikit-learn, Spark, your own) as a managed job and as a pipeline step"
  - "Training-serving skew is prevented by sharing one implementation: an inference pipeline with the fitted preprocessing container, or features served from a feature store"
pretest: [fe-data-wrangler, fe-databrew]
---

AWS offers several ways to transform data, and most exam scenarios hint clearly at which one
they want: a persona ("analysts who don't code"), a scale ("petabytes"), a latency ("each
record as it arrives") or an operational preference ("no clusters to manage").

## The tools

### SageMaker Data Wrangler

Data Wrangler is the visual data preparation tool of SageMaker AI, now part of **SageMaker
Canvas**. You import data from S3, Athena, Redshift, Snowflake and other sources and build a
**data flow**:

- 300+ built-in transforms: imputation, encoding, scaling, outlier handling, text and date
  operations, balancing, and more;
- custom transforms in PySpark, pandas or SQL;
- a **Data Quality and Insights report**: missing values, duplicates, target leakage, feature
  correlation, outliers and a quick model to estimate how predictive the features are;
- export of the flow as a **Processing job**, a **SageMaker Pipelines** step, a **Feature
  Store** ingestion job or Python code, so the same steps run in production;
- large datasets processed on EMR Serverless.

Choose it for ML-focused, visual exploration and preparation by data scientists who want to move
quickly and then operationalize.

### AWS Glue DataBrew

DataBrew is visual, no-code data preparation for **analysts**: 250+ prebuilt transformations,
**recipes** (a saved, versioned list of steps) applied by **jobs** on a schedule, **profile jobs**
with column statistics, **data quality rules**, and transformations for personal data (redact,
mask, hash, encrypt). Choose it when the scenario stresses *no code*, *business users* or
*reusable cleaning steps*.

### AWS Glue ETL

Glue runs **serverless Apache Spark** (PySpark or Scala) and Python shell jobs:

- DynamicFrames and the Glue Data Catalog for schemas; Glue Studio for visual authoring;
- **job bookmarks** to process only new data, **triggers** and **workflows** to chain jobs;
- connectors for JDBC databases, DynamoDB, Kafka and others;
- **FindMatches** for fuzzy deduplication, **sensitive data detection**, **Glue Data
  Quality**;
- **streaming ETL** with Spark Structured Streaming from Kinesis or Kafka.

Choose it for scheduled, code-based ETL at scale *without managing clusters*.

### Amazon EMR

EMR runs open-source big data frameworks (Spark, Hive, Presto/Trino, Flink, HBase) on EC2
clusters, on Amazon EKS, or as **EMR Serverless**. You control versions, configuration, instance
types (including Spot) and libraries. Choose it for very large or long-running workloads, custom
framework configuration, or teams that already run Spark and want that control.

### SageMaker AI Processing

A processing job runs a container with inputs from S3 and outputs back to S3: the
**SKLearnProcessor**, **PySparkProcessor**, framework processors, or your own image. It is the
natural home for feature engineering, evaluation scripts and bias reports **inside SageMaker
Pipelines**, because each run is tracked with its inputs and outputs.

### And the rest

- **Amazon Athena** `CREATE TABLE AS SELECT` for SQL transformations that write Parquet.
- **AWS Lambda** for per-record transformations, especially on streams and in Firehose.
- **Managed Service for Apache Flink** for stateful streaming transformations.
- **Amazon Redshift** SQL when the data already lives in the warehouse.

## Choosing

| Scenario says... | Choose |
|---|---|
| Analysts, no code, recurring cleaning, visual recipes | Glue DataBrew |
| Data scientists, visual ML preparation, quick insights, export to a pipeline | Data Wrangler |
| Scheduled Spark ETL, serverless, incremental loads | AWS Glue ETL |
| Full control of Spark or Hive, custom configuration, existing Hadoop skills | Amazon EMR |
| A preprocessing or evaluation step in SageMaker Pipelines | SageMaker Processing |
| Transform each streaming record, lightweight | Lambda (or a Firehose transformation) |
| Windows and aggregations over streams | Managed Service for Apache Flink |
| SQL over cataloged S3 data | Athena CTAS |

```question
id: fe-q-tool-choice
prompt: A data engineering team must run a large PySpark job each night that joins new records from S3 with a JDBC source, processing only data added since the last run. It wants no cluster management. Which option fits best?
choices:
  - text: An AWS Glue ETL job with job bookmarks, started by a scheduled trigger
    correct: true
  - text: AWS Glue DataBrew
    why: DataBrew is for visual, no-code recipes, not custom PySpark joins.
  - text: An Amazon EMR cluster on EC2 that runs all the time
    why: It works, but leaves cluster sizing and lifecycle to the team.
  - text: A Lambda function triggered nightly
    why: Lambda's 15-minute limit and memory cap rule out large Spark-style joins.
explanation: Glue is serverless Spark with incremental processing through job bookmarks and built-in scheduling.
```

## Training-serving skew

The transformations applied in training must be applied **identically** at inference. When
the notebook uses one implementation and the production service another, small differences
(a different median, a new category order, a different tokenizer) silently degrade quality.
This is **training-serving skew**.

Ways to prevent it:

- **One fitted artifact.** Save the fitted preprocessing (imputers, scalers, encoders) with the
  model and load it in the inference code.
- **SageMaker AI inference pipelines.** An endpoint can chain two to fifteen containers: for
  example a scikit-learn container that applies the fitted preprocessing, then the XGBoost
  model. The same preprocessing artifact also works in batch transform.
- **A feature store.** Compute features once, store them, and read the same values for training
  (offline store) and inference (online store).
- **Export the flow.** Data Wrangler and DataBrew flows can be exported or rerun as jobs, so the
  production data passes through the steps you designed.

```mermaid
flowchart LR
  R[Raw request] --> P["Container 1:<br/>fitted preprocessing<br/>(scikit-learn)"]
  P --> M["Container 2:<br/>model<br/>(XGBoost)"]
  M --> O[Prediction]
```

```card
id: fe-c-skew
front: What is training-serving skew and how do you prevent it?
back: A difference between how features are computed for training and for inference. Prevent it with one shared, fitted preprocessing artifact, an inference pipeline, or a feature store serving the same features to both.
```

```card
id: fe-c-databrew-vs-wrangler
front: DataBrew or Data Wrangler?
back: DataBrew for analysts who need no-code, scheduled, reusable cleaning recipes; Data Wrangler for data scientists doing visual ML preparation and exporting it to Processing jobs, Pipelines or Feature Store.
```

```question
id: fe-q-inference-pipeline
prompt: A model expects scaled and one-hot encoded inputs, but client applications send raw JSON records. You want one endpoint that accepts raw records and applies exactly the preprocessing used in training. What should you deploy?
choices:
  - text: A SageMaker AI inference pipeline with a container for the fitted preprocessing followed by the model container
    correct: true
  - text: Two separate endpoints, one for preprocessing and one for the model, called one after the other by each client
    why: It works, but adds latency, cost and client complexity compared with a single pipeline endpoint.
  - text: A multi-model endpoint
    why: Multi-model endpoints host many models behind one endpoint; they do not chain steps.
  - text: Ask each client team to reimplement the preprocessing
    why: That is the recipe for training-serving skew.
explanation: An inference pipeline runs its containers in sequence on the same instances, so preprocessing and prediction share one endpoint and one deployment.
```

```reflect
prompt: Your organization has analysts who clean sales data in spreadsheets by hand every Monday, and data scientists who prototype features in notebooks that nobody can rerun. Which AWS tools would you introduce for each group, and how would their work reach production?
answer: Give the analysts Glue DataBrew, so their cleaning steps become recipes that scheduled jobs apply to each new file, with profiling and data quality rules. Give the data scientists Data Wrangler or Processing scripts, exported or wrapped as SageMaker Pipelines steps, so feature engineering runs reproducibly on new data. Store the resulting features in Feature Store or versioned Parquet so that training and inference use the same values.
```
