---
title: Streaming data ingestion
minutes: 30
objectives:
  - Choose between Kinesis Data Streams, Amazon Data Firehose, Amazon MSK and SQS for streaming data
  - Size a Kinesis data stream and pick a capacity mode
  - Deliver, transform and partition streaming data into a data lake without servers
  - Analyze streams in real time with Lambda and Managed Service for Apache Flink
key_points:
  - Kinesis Data Streams keeps ordered records per shard for 24 hours up to 365 days, so many consumers can read them independently and replay them
  - A provisioned shard takes 1 MB/s or 1,000 records/s of writes; a high-cardinality partition key spreads the load and avoids hot shards
  - On-demand capacity scales by itself and suits unpredictable traffic; provisioned shards are cheaper for steady, predictable traffic
  - Amazon Data Firehose delivers streams to S3, Redshift, OpenSearch, Iceberg tables and partners with buffering, compression, Parquet conversion and dynamic partitioning, but keeps nothing to replay
  - Amazon MSK runs Apache Kafka for applications that already use Kafka; Managed Service for Apache Flink analyzes streams in real time
pretest: [kds-vs-firehose, kds-hot-shard]
labs: [streaming-ingestion]
---

## Streams versus queues

A **queue** (Amazon SQS, from the integration module) hands each message to one consumer, which
deletes it once processed. A **stream** is an ordered log that keeps every record for a retention
period: many applications read the same records independently, each at its own position, and
can go back and read them again.

```mermaid
flowchart LR
  apps[Web and mobile apps] -->|PutRecords| kds[(Kinesis data stream)]
  kds --> lambda[Lambda:<br/>fraud alerts]
  kds --> flink[Managed Service for Apache Flink:<br/>live metrics per minute]
  kds --> fh[Amazon Data Firehose]
  fh -->|Parquet, partitioned by date| s3[(S3 data lake)]
```

One stream feeds three independent consumers here: alerts in seconds, live metrics, and an
archive for later analysis. With a queue, each event would reach only one of them.

## Amazon Kinesis Data Streams

A data stream is made of **shards**. A producer writes a record with a **partition key**; Kinesis
hashes the key to pick the shard, and records with the same key stay **in order** in that shard.
Records are kept for **24 hours** by default and up to **365 days**, and consumers track their
own position with sequence numbers, so a consumer with a bug can be fixed and replay the last
days.

| Per shard (provisioned mode) | Limit |
|---|---|
| Writes | 1 MB/s or 1,000 records/s |
| Reads, shared by all standard consumers | 2 MB/s, 5 read calls per second |
| Reads with **enhanced fan-out** | 2 MB/s for *each* registered consumer, pushed with about 70 ms latency |

Records can be up to 1 MiB, or up to 10 MiB when you raise the stream's maximum record size.
A stream can have up to 50 enhanced fan-out consumers.

**Capacity modes:**

- **Provisioned** — you choose the number of shards and pay per shard-hour. Scale by changing the
  shard count (splitting or merging shards). Cheapest for steady, predictable traffic.
- **On-demand** — no shards to plan: the stream adapts to traffic, instantly absorbing up to
  double its peak of the last 30 days, and you pay per GB written and read. Best for new,
  spiky or unpredictable workloads. **On-demand Advantage**, an account-level option, lowers the
  per-GB prices in exchange for a minimum usage commitment, and lets you **warm** a stream's
  capacity before a known spike such as a product launch.

A **hot shard** happens when one partition key carries most of the traffic, for example a
partition key of `country` when most users are in one country. Writes to that shard fail with
`ProvisionedThroughputExceededException` while other shards sit idle. Use a key with many
distinct values (user ID, device ID), add shards, or switch to on-demand — and let producers
retry with backoff.

**Producers** use the SDK (`PutRecords` batches up to 500 records), the Kinesis Producer Library
(which aggregates small records), or services such as CloudWatch Logs subscriptions and AWS IoT
rules. **Consumers** are Lambda functions (an event source mapping reads batches per shard,
in order), applications built with the Kinesis Client Library (which tracks checkpoints in a
DynamoDB table), Firehose and Flink. Streams are encrypted at rest with KMS when you turn on
server-side encryption, and reachable privately through an interface VPC endpoint.

```question
id: kds-fan-out-consumers
prompt: >-
  A betting company publishes odds changes from its pricing engine. Five internal applications
  must each receive every change, in order per market, within 100 milliseconds. Today they poll
  the same Kinesis data stream, and they now fall behind during big events. What should a
  solutions architect do?
choices:
  - text: Register each application as an enhanced fan-out consumer of the stream
    correct: true
  - text: Replace the stream with an SQS standard queue that all five applications poll
    why: Each queue message goes to one consumer, and standard queues don't keep order.
  - text: Lower the stream's retention period to one hour
    why: Retention doesn't change read throughput.
  - text: Have one application copy the records into four more streams
    why: Adds latency, cost and code; enhanced fan-out solves this directly.
explanation: >-
  Standard consumers share 2 MB/s per shard and poll; enhanced fan-out pushes records to each
  registered consumer with its own 2 MB/s per shard and about 70 ms latency.
```

## Amazon Data Firehose

Amazon Data Firehose (called Kinesis Data Firehose until 2024) is the **no-code delivery**
service: it receives records — directly from producers, from a Kinesis data stream, from an MSK
topic, or from services like CloudWatch Logs and AWS WAF — and writes them to a destination:

- **Amazon S3**, **Apache Iceberg tables** (including S3 Tables) and **Amazon Redshift** (through
  S3 and a `COPY`);
- **Amazon OpenSearch Service** and OpenSearch Serverless;
- **Splunk**, **Snowflake**, HTTP endpoints and partners such as Datadog.

Firehose **buffers** records and writes when the buffer reaches its size (1 to 128 MiB) or its
interval (0 to 900 seconds) — so delivery is **near real time**, from seconds to minutes. On the
way it can:

- **compress** files (GZIP, Snappy, ZIP);
- **convert JSON to Parquet or ORC**, using a table schema from the Glue Data Catalog, so later
  queries scan a fraction of the data;
- write to **prefixes built from the data** (dynamic partitioning), such as
  `customer_id=42/year=2026/`;
- **transform** records with a Lambda function;
- send records it could not deliver or transform to an **error prefix** in S3, and back up the
  source records.

Firehose scales by itself, and you pay per GB it ingests (plus conversion and partitioning). It
keeps nothing for later: there is no replay, and each Firehose stream has one destination. When
you need replay or several consumers, put a Kinesis data stream in front of it, as in the lab.

:::exam Exam tip
*"Load streaming data into S3, Redshift or OpenSearch with the least operational overhead"* →
**Amazon Data Firehose**. *"Real time, several consumers, ordering, replay"* → **Kinesis Data
Streams**. *"The company already uses Apache Kafka"* → **Amazon MSK**. Firehose is near real
time (it buffers); if a question insists on sub-second processing by custom code, it's Kinesis
Data Streams with Lambda or Flink.
:::

## Analyzing streams in real time

- **Lambda** with a Kinesis event source mapping suits per-record or per-batch logic: alerts,
  enrichment, writing to DynamoDB. Up to 10 batches per shard can run in parallel (parallelization
  factor), and failed batches can be split and sent to an on-failure destination.
- **Amazon Managed Service for Apache Flink** runs Apache Flink applications (Java, Python, Scala
  or SQL) without servers: aggregations over time **windows**, joins between streams, anomaly
  detection, with state that survives failures. It replaced Kinesis Data Analytics for SQL, which
  stopped running applications in January 2026. **Flink Studio** notebooks let analysts query a
  stream interactively.

## Amazon MSK

**Amazon Managed Streaming for Apache Kafka** runs Apache Kafka clusters across AZs, so
applications that already use the Kafka APIs, tools and connectors move without code changes.

- **MSK Provisioned** — you choose brokers. **Express brokers** handle more throughput per broker,
  scale faster and need no storage management; Standard brokers give you full control.
- **MSK Serverless** — Kafka without capacity planning, paid per use.
- **MSK Connect** runs Kafka Connect connectors, for example to stream database changes into a
  topic or a topic into S3.

| | Kinesis Data Streams | Amazon Data Firehose | Amazon MSK | Amazon SQS |
|---|---|---|---|---|
| What it is | Managed stream | Managed delivery to a destination | Managed Apache Kafka | Managed queue |
| Consumers | Many, each reads everything | One destination per stream | Many consumer groups | Each message to one consumer |
| Replay | Within retention (up to 365 days) | No | Within topic retention | No |
| Ordering | Per shard (partition key) | Not guaranteed | Per partition | FIFO queues only |
| You manage | Capacity mode (or shards) | Buffer and format settings | Cluster or serverless settings | Almost nothing |

```card
id: c-stream-picker
front: Kinesis Data Streams, Data Firehose, MSK or SQS?
back: Data Streams — real-time stream that many consumers read, ordered per shard, with replay. Firehose — no-code, near-real-time delivery into S3, Redshift, OpenSearch, Iceberg or partners, with conversion and partitioning. MSK — the application already speaks Kafka. SQS — tasks for workers, each message processed once.
```

```reflect
prompt: >-
  A ride-hailing app sends the position of each of 50,000 active drivers every 2 seconds, about
  200 bytes per message. How many provisioned shards does the stream need, and when would you
  choose on-demand instead?
answer: >-
  50,000 drivers sending every 2 seconds is 25,000 records per second, about 5 MB/s. A shard
  takes 1,000 records/s or 1 MB/s, so the record count decides: at least 25 shards, plus headroom
  for peaks — and the driver ID as partition key keeps each driver's positions in order and spreads
  the load. If the number of active drivers swings widely over the day, or the service is new and
  its traffic unknown, on-demand mode avoids both over-provisioning and throttling; for steady,
  well-known traffic, provisioned shards cost less.
```
