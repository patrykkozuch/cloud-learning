---
title: Streaming ingestion
minutes: 30
objectives:
  - Choose between Kinesis Data Streams, Amazon Data Firehose, Managed Service for Apache Flink and Amazon MSK
  - Size a Kinesis data stream and choose a partition key
  - Deliver streams to S3 as partitioned, compressed Parquet with Firehose
  - Transform streaming data with Lambda, Flink or Spark, and troubleshoot throttling and lag
key_points:
  - "Kinesis Data Streams: ordered per partition key, many independent consumers, replay within the retention period (24 hours by default, up to 365 days)"
  - "A provisioned shard takes 1 MB/s or 1,000 records/s of writes; on-demand mode scales capacity for you; a low-cardinality partition key creates hot shards"
  - "Amazon Data Firehose is fully managed delivery: it buffers, optionally transforms with Lambda, converts JSON to Parquet or ORC, compresses and writes to S3 and other destinations"
  - "Managed Service for Apache Flink does stateful processing: windows, aggregations, joins and real-time features"
  - "Amazon MSK runs Apache Kafka, so existing Kafka clients work unchanged; Kinesis Video Streams ingests media"
pretest: [ing-firehose-parquet, ing-kds-ordering]
labs: [streaming-ingestion]
---

Many ML systems learn from events: clicks, transactions, sensor readings, app logs. Streaming
ingestion collects them as they happen, lands them in the data lake for training, and, for
real-time use cases, computes features within seconds.

```mermaid
flowchart LR
  P[Producers:<br/>apps, devices, logs] --> KDS[Kinesis Data Streams]
  KDS --> L[Lambda: validate,<br/>enrich, filter]
  L --> FH[Amazon Data Firehose]
  FH --> S3[(S3: Parquet,<br/>partitioned by date)]
  KDS --> FL[Managed Service for<br/>Apache Flink]
  FL --> FS[(Online features:<br/>Feature Store or DynamoDB)]
  S3 --> T[Training]
  FS --> I[Real-time inference]
```

## Kinesis Data Streams

A **data stream** is an ordered, replayable log of records, split into **shards**.

- Each record carries a **partition key**. Kinesis hashes it to choose the shard, and records
  with the same key stay in order within that shard.
- **Capacity.** In provisioned mode each shard takes up to **1 MB/s or 1,000 records/s** of
  writes and serves 2 MB/s of reads. In **on-demand** mode Kinesis scales shards for you, which
  suits unpredictable traffic.
- **Retention** is 24 hours by default and can be raised up to 365 days, so consumers can replay
  history: to rebuild a feature table, or to reprocess events after a bug fix.
- **Consumers** each track their own position: AWS Lambda, applications built with the Kinesis
  Client Library, Flink, Firehose, Glue streaming jobs. With **enhanced fan-out**, each
  registered consumer gets its own 2 MB/s per shard instead of sharing it.

Producers write with `PutRecord` or, much more efficiently, `PutRecords` (up to 500 records per
call). `PutRecords` can partially fail, so a producer must check `FailedRecordCount` and retry
only the failed records:

```python
response = kinesis.put_records(StreamName="clicks", Records=batch)
if response["FailedRecordCount"]:
    retry = [rec for rec, res in zip(batch, response["Records"]) if "ErrorCode" in res]
    # back off, then send `retry` again
```

### Choosing a partition key

The partition key decides both **ordering** and **load distribution**. Use a key with many
distinct, evenly used values, such as a user, device or session ID. A key such as country or
event type sends most traffic to a few **hot shards**: adding shards does not help, because the
same key always hashes to the same shard.

```question
id: ing-q-partition-ordering
prompt: Fraud features need every card's transactions in order. Which partition key should the producer use?
choices:
  - text: The card number (or a token for it)
    correct: true
  - text: A random UUID for each record
    why: Random keys spread load perfectly but scatter one card's transactions across shards, losing their order.
  - text: The merchant country
    why: Low cardinality creates hot shards, and one card's transactions abroad would land elsewhere.
  - text: The same constant key for all records
    why: Everything would go to one shard.
explanation: Ordering is guaranteed only within a shard, so the key must group the records that need to stay in order, while still having enough distinct values to spread load.
```

## Amazon Data Firehose

Firehose (formerly Kinesis Data Firehose) is **managed delivery**: no shards and no consumers to
run. Records come in through Direct PUT, from a Kinesis data stream or from Amazon MSK, and
Firehose:

1. **Buffers** them until a size (1 to 128 MB) or time (0 to 900 seconds) threshold is reached.
2. Optionally **transforms** each batch with a **Lambda function** that returns each record as
   `Ok`, `Dropped` or `ProcessingFailed`.
3. Optionally **converts** JSON to **Parquet or ORC** using a table schema from the Glue Data
   Catalog.
4. **Partitions** output with prefix expressions such as
   `events/dt=!{timestamp:yyyy-MM-dd}/` or with **dynamic partitioning** on fields inside the
   records.
5. **Compresses** (GZIP, Snappy, ZIP) and **encrypts** (SSE-KMS) the objects.
6. **Delivers** to S3, Redshift, OpenSearch Service, Splunk, Snowflake, Apache Iceberg tables
   or any HTTP endpoint. Records that fail go to an **error output prefix**.

```card
id: ing-c-firehose-steps
front: What can Amazon Data Firehose do to records on their way to S3?
back: Buffer by size or time, transform with Lambda, convert JSON to Parquet or ORC, partition by timestamp or record fields, compress, encrypt, and send failures to an error prefix.
```

:::exam Data Streams or Firehose?
Choose **Firehose** for *load data into S3 (or Redshift, OpenSearch) with minimal management*,
when near real time (seconds to minutes) is enough. Choose **Kinesis Data Streams** when you need
*custom consumers*, *multiple applications reading the same data*, *ordering*, *replay* or
*sub-second processing*. They are often combined: a data stream for real-time consumers, with
Firehose as one of them, archiving everything to S3.
:::

## Stateful processing: Managed Service for Apache Flink

Lambda handles one batch of records at a time. Many ML features need **state across records**:
"number of transactions for this card in the last 10 minutes", "average sensor reading over a
5-minute sliding window", "join clicks with impressions". Amazon Managed Service for Apache
Flink (formerly Kinesis Data Analytics) runs Apache Flink applications in Java, Python or SQL,
with:

- keyed state and tumbling, sliding and session **windows**;
- event-time processing and watermarks for late events;
- exactly-once checkpoints;
- sinks such as Kinesis, Firehose, S3, DynamoDB, OpenSearch, and feature stores.

Use it to compute **real-time features** for online inference and to detect anomalies on the
stream itself.

```question
id: ing-q-flink-window
prompt: A fraud model needs, at prediction time, the number of transactions each card made in the last 10 minutes. Events arrive on a Kinesis data stream. What should compute this feature?
choices:
  - text: A Managed Service for Apache Flink application with a sliding window keyed by card, writing the counts to an online store
    correct: true
  - text: Amazon Data Firehose with a Lambda transformation
    why: The transformation function sees one buffered batch at a time and keeps no state between batches.
  - text: A nightly AWS Glue job
    why: A feature that must be 10 minutes fresh cannot come from a nightly batch.
  - text: Amazon Athena queries on the stream
    why: Athena queries data at rest in S3.
explanation: Windowed, per-key aggregation over a stream is what Flink is built for. The online store serves the latest value to the model with low latency.
```

## Apache Kafka: Amazon MSK

Amazon Managed Streaming for Apache Kafka runs open-source Kafka. Choose it when producers and
consumers already speak Kafka, when you need Kafka's ecosystem (Kafka Connect through MSK
Connect, Schema Registry, Kafka Streams), or when migrating from self-managed Kafka without code
changes. **MSK Serverless** removes broker sizing. Firehose, Lambda, Flink and Glue can all read
from MSK.

## Video and media

**Amazon Kinesis Video Streams** ingests, stores and indexes video and audio from cameras and
devices, with playback and integration with Rekognition Video or your own consumers that sample
frames for inference.

## Transforming streaming data

| Option | Good for |
|---|---|
| Lambda consumer on a data stream | Per-record validation, enrichment, filtering, routing; simple and serverless |
| Lambda transformation in Firehose | Cleaning and masking records on their way to S3 |
| Managed Service for Apache Flink | Stateful aggregations, windows, joins, real-time features |
| AWS Glue streaming ETL or EMR (Spark Structured Streaming) | Micro-batch Spark jobs, reusing Spark code written for batch |

A Lambda function reading a data stream uses an **event source mapping**: tune the batch size,
the batching window, the **parallelization factor** (up to 10 concurrent batches per shard),
and on-failure destinations and **bisect on error** so that one bad record does not block a
shard.

## Troubleshooting

| Symptom (CloudWatch) | Meaning | Fix |
|---|---|---|
| `WriteProvisionedThroughputExceeded` | Producers exceed shard capacity, or a hot shard | More shards or on-demand mode; a higher-cardinality partition key; `PutRecords` batching with retries |
| `ReadProvisionedThroughputExceeded` | Too many consumers share 2 MB/s per shard | Enhanced fan-out, fewer polling consumers |
| `GetRecords.IteratorAgeMilliseconds` keeps rising | Consumers fall behind | More shards, a higher Lambda parallelization factor, faster processing, enhanced fan-out |
| Records missing in S3, objects in the error prefix | Lambda transformation or format conversion failed | Read the error records, fix the schema or function, reprocess |
| Very many small objects in S3 | Firehose buffer too small or interval too short | Larger buffer size and interval, or compact downstream |

```reflect
prompt: Design the ingestion for a mobile app's click events that must (1) be archived in S3 for nightly training and (2) feed a real-time "clicks in the last 5 minutes" feature. Which services do you use, and why each one?
answer: "Producers write to a Kinesis data stream (on-demand mode, user or session ID as partition key) so that several consumers can read the same ordered events. Firehose reads the stream and archives it to S3 as partitioned, compressed Parquet for training, with an error prefix for failures. A Managed Service for Apache Flink application reads the same stream, keeps a 5-minute window per user and writes the counts to an online feature store for real-time inference."
```
