# Stream clicks into the data lake

The shop's website already sends every click to the Kinesis data stream `saa-clicks`, but nothing
reads it, and records disappear after 24 hours. The analytics team wants the clicks in the data
lake bucket `saa-clickstream-lake`, ready for Athena, and a live dashboard that reads the newest
files.

| # | Requirement |
|---|---|
| 1 | The stream absorbs traffic spikes without capacity planning, keeps records for **7 days** for replays, and encrypts them at rest |
| 2 | An **Amazon Data Firehose** stream named `saa-clicks-to-lake` reads every record from the stream — no consumer code to run |
| 3 | Files land under `raw/clicks/` in **Hive-style date partitions** (`year=2026/month=05/day=14/`); records that fail go to their own prefix |
| 4 | Files are **GZIP-compressed** |
| 5 | Events reach S3 within **15 seconds**; during bursts, files can grow to 64 MiB |
| 6 | Firehose's role can only read this stream and write to this bucket |

```mermaid
flowchart LR
  web[Website] -->|PutRecord| kds[(Kinesis Data Streams<br/>saa-clicks, on demand)]
  kds --> fh[Amazon Data Firehose<br/>buffer, compress]
  fh -->|raw/clicks/year=/month=/day=| s3[(S3 data lake)]
  fh -. failed records .-> err[(errors/clicks/)]
  s3 --> athena[Athena, dashboards]
```

Complete the **TODOs** in `streaming.tf`, then **Init**, **Apply** and **Run checks**:

1. Switch the stream to `ON_DEMAND` mode (remove `shard_count`), set `retention_period` in hours,
   and set `encryption_type = "KMS"` with `kms_key_id = "alias/aws/kinesis"`.
2. Create an IAM role that `firehose.amazonaws.com` can assume, with an inline policy that allows
   `kinesis:DescribeStream`, `kinesis:GetShardIterator`, `kinesis:GetRecords` and
   `kinesis:ListShards` on the stream, `kms:Decrypt` through Kinesis (condition
   `kms:ViaService = kinesis.us-east-1.amazonaws.com`), and `s3:PutObject`,
   `s3:AbortMultipartUpload`, `s3:GetBucketLocation` and `s3:ListBucket` on the bucket and its
   objects.
3. Add the Firehose stream with the stream as its source:

   ```hcl
   resource "aws_kinesis_firehose_delivery_stream" "clicks" {
     name        = "saa-clicks-to-lake"
     destination = "extended_s3"

     kinesis_source_configuration {
       kinesis_stream_arn = ...
       role_arn           = ...
     }

     extended_s3_configuration {
       role_arn   = ...
       bucket_arn = ...
       # steps 4 and 5
     }
   }
   ```

4. In `extended_s3_configuration`, set a `prefix` built from `raw/clicks/` and
   `!{timestamp:yyyy}`, `!{timestamp:MM}` and `!{timestamp:dd}` expressions, an
   `error_output_prefix` such as `errors/clicks/!{firehose:error-output-type}/`, and
   `compression_format`.
5. Set `buffering_interval` (seconds) and `buffering_size` (MiB) to meet requirement 5.

:::note About the emulator
The emulator really delivers records from the stream to the bucket, so the last check puts a test
click into `saa-clicks` and waits for it to appear in S3. On AWS, an on-demand stream is billed
per stream-hour and per GB written and read, retention beyond 24 hours costs extra, and Firehose
charges per GB ingested.
:::

**Explore:**

- List the delivered files with
  `aws s3 ls s3://saa-clickstream-lake/raw/clicks/ --recursive`. Why are a 10-second buffer and
  many small files a trade-off for Athena queries and S3 request costs?
- Firehose can also convert JSON to **Parquet** with a schema from the Glue Data Catalog. What
  would that change for query cost?
- A fraud model must react to each click within a second and keep running totals per user. Would
  you add another Firehose stream, a Lambda function or Amazon Managed Service for Apache Flink —
  and why?
