# Streaming ingestion with Kinesis and Firehose

A recommendation team wants shoppers' clicks in two places: in a **Kinesis data stream**, where
real-time consumers compute features within seconds, and in the **data lake**, cleaned and
partitioned by day for training.

```mermaid
flowchart LR
  P[producer.py] -->|PutRecords| K[Kinesis Data Streams<br/>clickstream]
  K -->|GetRecords| C[consumer.py<br/>clean and enrich]
  C -->|PutRecordBatch| F[Data Firehose<br/>clicks-to-s3]
  F -->|GZIP JSON lines| S[(S3 ml-stream-landing<br/>clicks/year=/month=/day=)]
```

Complete the **TODOs**:

1. **`main.tf`** - the stream uses **on-demand** capacity, because traffic is spiky, and keeps
   records for **48 hours** so consumers can replay after a bug fix.
2. **`main.tf`** - Firehose writes to **Hive-style date folders**
   (`clicks/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/`), sends failed
   records to an **error prefix** with `!{firehose:error-output-type}`, and compresses files with
   **GZIP**.
3. **`producer.py`** - `send_with_retries` sends at most **500 records per call**, resends **only
   the failed records** with **exponential backoff**, and gives up with an exception after a few
   attempts. PutRecords can succeed partially: throttled records come back with an `ErrorCode`.
4. **`consumer.py`** - `enrich` drops events that aren't valid JSON, lack a required field or
   have an unparseable timestamp, lower-cases the page, and adds `event_date`, `event_hour` and
   `is_checkout`.
5. **`consumer.py`** - `deliver` writes newline-terminated JSON with PutRecordBatch, with the same
   batching and retry rules as the producer.

Then **Init**, **Apply**, **Run producer**, **Run consumer** and **Run checks**.

:::note What the emulator does and doesn't do
The emulator stores and serves stream records and delivers Firehose data to S3 with the same
prefixes and compression as AWS. In AWS you would usually let Firehose read the Kinesis stream
directly (a Kinesis source) and transform records with a Lambda function; the emulator doesn't
deliver from a Kinesis source, so here your consumer forwards the events, which also lets you test
the retry logic. Zero buffering keeps the lab fast; production streams buffer for a minute or more
to write fewer, larger files.
:::

:::tip Exam angle
Kinesis Data Streams for replay and custom consumers; Firehose for managed delivery and format
conversion; Managed Service for Apache Flink for windowed features. Partial failures of batch
APIs, and retries with backoff, appear in questions about lost records.
:::

**Explore:** `aws kinesis describe-stream-summary --stream-name clickstream` and
`aws firehose describe-delivery-stream --delivery-stream-name clicks-to-s3`.
