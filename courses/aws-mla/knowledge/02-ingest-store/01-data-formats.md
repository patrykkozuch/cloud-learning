---
title: Data formats for ML
minutes: 20
objectives:
  - Tell structured, semi-structured and unstructured data apart, and where each usually lives
  - Compare row-oriented and columnar formats and choose one for an access pattern
  - Prepare data in the formats that SageMaker AI built-in algorithms and Amazon Bedrock expect
  - Size, compress and partition files so that query engines and training jobs read them efficiently
key_points:
  - "Columnar formats (Parquet, ORC) read only the columns a query needs and compress well: use them for analytics and large training datasets"
  - "Row formats (CSV, JSON Lines, Avro) suit record-at-a-time writes and streaming; Avro carries its schema and supports schema evolution"
  - "SageMaker AI built-in XGBoost and Linear Learner read CSV with the label in the first column and no header; RecordIO-protobuf is the most efficient format for many built-ins in Pipe mode"
  - "JSON Lines is the format of Ground Truth manifests, Bedrock fine-tuning data and Bedrock batch inference"
  - "Avoid millions of tiny files: aim for objects of roughly 100 MB to 1 GB, use splittable compression, and partition by the columns you filter on"
pretest: [ing-parquet-athena, ing-recordio]
labs: [data-lake]
---

The same dataset can be ten times faster and cheaper to use in one format than in another. A
query engine charges you for the bytes it scans; a training job waits for every byte it
downloads. Choosing the format is one of the first storage decisions you make, and the exam
expects you to choose by **access pattern**.

## Structured, semi-structured, unstructured

| Kind | Examples | Typical home on AWS |
|---|---|---|
| Structured | Tables of customers, transactions, sensor readings | Amazon RDS, Amazon Redshift, Parquet files in S3 |
| Semi-structured | JSON events, logs, nested API responses | S3 (JSON Lines), DynamoDB, OpenSearch Service |
| Unstructured | Images, audio, video, PDFs, free text | S3, with metadata in a database or catalog |

ML pipelines usually turn everything into structured, numeric features in the end, but the raw
data arrives in all three forms. Generative AI adds a twist: unstructured text and images are
used directly, as documents for retrieval or examples for fine-tuning.

## Row-oriented and columnar formats

A **row-oriented** format stores one record after another. Writing a record is cheap, and
reading whole records is natural. A **columnar** format stores all values of one column
together. Reading a few columns out of many is cheap, and similar values next to each other
compress very well.

```mermaid
flowchart LR
  subgraph Row["Row-oriented (CSV, JSON, Avro)"]
    r1["id=1, age=34, plan=basic"]
    r2["id=2, age=51, plan=pro"]
  end
  subgraph Col["Columnar (Parquet, ORC)"]
    c1["id: 1, 2"]
    c2["age: 34, 51"]
    c3["plan: basic, pro"]
  end
```

| Format | Layout | Schema | Strengths | Watch out for |
|---|---|---|---|---|
| CSV | Row | None (header at best) | Universal, human-readable, accepted by most tools | No types, quoting problems, large and slow at scale |
| JSON / JSON Lines | Row | None, self-describing keys | Nested data, events, APIs; JSONL streams line by line | Verbose; one big JSON array cannot be split |
| Apache Avro | Row | Embedded, with schema evolution | Streaming and Kafka pipelines, record-at-a-time writes | Not efficient for reading a few columns |
| Apache Parquet | Columnar | Embedded, typed | Analytics (Athena, Redshift Spectrum, Spark), large training sets | Writing records one at a time is costly |
| Apache ORC | Columnar | Embedded, typed | Hive and Spark analytics, similar to Parquet | Less common outside the Hadoop ecosystem |
| RecordIO-protobuf | Row (binary records) | Protobuf messages | Efficient streaming into SageMaker AI built-in algorithms | Specific to that use; needs conversion |

:::exam Keywords that point to a format
*Query a few columns*, *reduce Athena cost*, *analytics* → Parquet or ORC.
*Schema evolution*, *streaming*, *Kafka* → Avro.
*One record per line*, *manifest*, *fine-tuning dataset* → JSON Lines.
*Pipe mode*, *built-in algorithm*, *most efficient* → RecordIO-protobuf.
:::

```question
id: ing-q-format-choice
prompt: A team appends sensor events to S3 every few seconds and, every night, trains a model on 6 of the 200 fields across a year of history. Which pair of formats fits these two access patterns best?
choices:
  - text: Write the raw events as JSON Lines or Avro, then convert them to partitioned Parquet for training
    correct: true
  - text: Write and train directly from CSV
    why: CSV makes the nightly job read all 200 fields of every row.
  - text: Write each event as its own Parquet file
    why: Millions of tiny Parquet files lose most of the format's benefits and slow everything down.
  - text: Store events as images
explanation: Row formats suit frequent small writes; columnar formats suit large reads of a few columns. A conversion step (Firehose format conversion, Glue or Spark) links the two.
```

## What SageMaker AI and Bedrock expect

**Built-in algorithms** document their accepted content types. The common ones:

| Algorithm | Training formats |
|---|---|
| XGBoost | CSV (label first, no header), LIBSVM, Parquet, RecordIO-protobuf |
| Linear Learner, Factorization Machines, K-Means, PCA | RecordIO-protobuf (best in Pipe mode), CSV for most |
| DeepAR | JSON Lines, one time series per line, or Parquet |
| BlazingText | Text files: one sentence per line, or `__label__<class>` prefixes for classification |
| Image classification, object detection | Image files with a JSON Lines manifest or RecordIO |

:::warning CSV for built-in algorithms
For `text/csv` training data, built-in algorithms expect **no header row** and the **label in the
first column**. A header row is read as a data row, and a label in the wrong column trains a
model that predicts a feature. At inference time, send the same columns without the label.
:::

**Script mode** reads whatever your code reads: Parquet with pandas or PyArrow, images with
PyTorch data loaders, TFRecord with TensorFlow.

**Amazon Bedrock** and **Ground Truth** use **JSON Lines**: one JSON object per line. A
fine-tuning dataset for an Amazon Nova model uses the Bedrock conversation schema:

```json
{"schemaVersion": "bedrock-conversation-2024", "system": [{"text": "You are a support assistant."}], "messages": [{"role": "user", "content": [{"text": "My invoice is wrong."}]}, {"role": "assistant", "content": [{"text": "Sorry to hear that. Which invoice number?"}]}]}
{"schemaVersion": "bedrock-conversation-2024", "system": [{"text": "You are a support assistant."}], "messages": [{"role": "user", "content": [{"text": "Cancel my plan."}]}, {"role": "assistant", "content": [{"text": "I can help with that. Can you confirm the account email?"}]}]}
```

Each model family documents its own schema, so check the format for the model you customize.
The generative AI data module returns to fine-tuning datasets.

```card
id: ing-c-xgboost-csv
front: How must CSV training data be laid out for SageMaker AI built-in algorithms such as XGBoost?
back: No header row, label in the first column, content type text/csv.
```

## Size, compression and partitioning

Three habits make any format faster:

1. **Avoid tiny files.** Every object read is a request with its own latency. Millions of 10 KB
   files make Athena, Spark and training jobs slow. Aim for objects of roughly 100 MB to 1 GB,
   and compact small files regularly (Glue, Spark or Athena CTAS).
2. **Compress, with a splittable codec.** Snappy and Zstandard inside Parquet or ORC compress
   each block, so engines can still read files in parallel. A gzip-compressed CSV cannot be
   split: one worker must read the whole file.
3. **Partition by what you filter on.** Hive-style prefixes such as
   `s3://lake/clicks/dt=2026-12-07/` let Athena, Glue and Spark skip whole partitions. Choose
   partition keys with moderate cardinality (date, region), not user IDs, which would create
   millions of tiny partitions.

```
s3://ml-lake/curated/clicks/
  dt=2026-12-06/part-0000.snappy.parquet   (≈ 256 MB)
  dt=2026-12-06/part-0001.snappy.parquet
  dt=2026-12-07/part-0000.snappy.parquet
```

```question
id: ing-q-partition-key
prompt: A 10 TB events table in S3 is queried almost always with a filter on event date, and sometimes on country. Which partitioning scheme is best?
choices:
  - text: Partition by date, optionally by country inside each date
    correct: true
  - text: Partition by user ID
    why: Millions of user IDs would create millions of tiny partitions and files.
  - text: Partition by event ID
    why: Every event would become its own partition.
  - text: Do not partition; Parquet makes partitioning unnecessary
    why: Parquet skips columns, partitioning skips files. They work together.
explanation: Partition on the columns most queries filter on, with a cardinality that keeps partitions large.
```

## Unstructured data

Images, audio, video and documents stay in their native formats (JPEG, PNG, WAV, FLAC, MP4,
PDF) in S3. What makes them usable for ML is the metadata next to them: labels, source,
timestamps, consent flags, and the S3 key. Keep that metadata in a queryable place (a Glue
table, DynamoDB or a JSON Lines manifest) so that training jobs and analysts never have to list
or open every object to find what they need.

```reflect
prompt: Explain why converting a CSV dataset to partitioned Parquet makes Athena queries both faster and cheaper, and when you would still keep data in CSV or JSON Lines.
answer: Parquet stores columns separately and compresses them, so Athena reads only the needed columns, and partitions let it skip whole prefixes; Athena bills per byte scanned, so fewer bytes means lower cost as well as speed. Row formats remain the right choice for record-at-a-time writes and streaming, for tools that require them (built-in algorithms reading CSV, Bedrock and Ground Truth reading JSON Lines), and for small datasets where simplicity matters more.
```
