---
title: Storing, extracting and merging ML data
minutes: 30
objectives:
  - Organize an S3 data lake for ML with zones, prefixes, storage classes and lifecycle rules
  - Catalog, query and govern lake data with the AWS Glue Data Catalog, Athena and Lake Formation
  - Choose between S3, EBS, EFS and FSx for Lustre, and between File, FastFile and Pipe input modes
  - Extract data from RDS, DynamoDB, Redshift and OpenSearch Service, and merge sources into one dataset
  - Troubleshoot capacity and scalability problems in ingestion and storage
key_points:
  - "Amazon S3 is the default home for ML data: organize it in zones (raw, curated, features), partition by date, and use lifecycle rules and storage classes for cost and retention"
  - "The Glue Data Catalog holds table schemas for Athena, EMR, Glue and Redshift Spectrum; crawlers infer them; Lake Formation adds column-, row- and cell-level permissions"
  - "File mode downloads before training, FastFile streams on demand with file semantics, Pipe streams sequentially; FSx for Lustre serves hot datasets at very high throughput"
  - "Extract without hurting production: DynamoDB export to S3, Redshift UNLOAD, Glue JDBC jobs with bookmarks, read replicas"
  - "S3 503 Slow Down means too many requests per prefix: use fewer, larger objects and more prefixes; DynamoDB and Kinesis throttling mean capacity or key design"
pretest: [ing-small-files, ing-fsx-lustre]
labs: [data-lake]
---

Training data is rarely in one place. Transactions are in a relational database, events in a
stream, profiles in DynamoDB, documents and images in S3. An ML engineer's first job is to
bring the relevant pieces together in storage that is cheap, fast enough, secure and
compliant.

## Amazon S3 as the ML data lake

S3 is the default for ML on AWS: virtually unlimited, eleven nines of durability, every ML and
analytics service reads from it, and storage costs fall with each colder storage class. A
typical layout separates data by how processed it is:

```
s3://acme-ml-lake/
  raw/        exactly as received, immutable, kept for reprocessing and audit
  curated/    cleaned, typed, deduplicated, partitioned Parquet
  features/   model-ready features and training/validation/test splits
  artifacts/  model artifacts, evaluation reports (often a separate bucket)
```

### Storage classes and lifecycle

| Class | Use for |
|---|---|
| S3 Standard | Data in active use: curated data, current features |
| S3 Intelligent-Tiering | Data with unknown or changing access patterns |
| S3 Standard-IA, One Zone-IA | Data read rarely but needed in milliseconds (One Zone if it can be recreated) |
| S3 Glacier Instant Retrieval | Archives read about once a quarter, needed in milliseconds |
| S3 Glacier Flexible Retrieval, Deep Archive | Compliance archives, restored in minutes to hours |
| S3 Express One Zone | Very high request rates with single-digit-millisecond latency, in one Availability Zone |

**Lifecycle rules** move objects between classes and expire them on a schedule: for example,
raw data to Glacier Deep Archive after 90 days, temporary training splits deleted after 30.

### Compliance and protection

Storage decisions are also compliance decisions:

- **Encryption** with SSE-S3 or SSE-KMS (customer managed keys when you must control and audit
  key use). Enforce it with default bucket encryption and a bucket policy.
- **Block Public Access** on every bucket that holds training data.
- **Versioning** to recover from accidental overwrites, and **S3 Object Lock** when records
  must be immutable for a retention period.
- **Data residency:** keep the bucket, and every job that reads it, in the Regions you are
  allowed to use.
- **Amazon Macie** discovers personal data in buckets, so you know where it is before you train
  on it.

### Performance

S3 scales request rates per prefix: at least **3,500 PUT/COPY/POST/DELETE** and **5,500
GET/HEAD** requests per second for each prefix. HTTP **503 Slow Down** responses mean a prefix
is getting more than it can absorb right now. The fixes: spread objects over more prefixes, make
objects larger and fewer, and retry with exponential backoff. For large objects, parallel
multipart uploads and byte-range GETs raise throughput.

```question
id: ing-q-503
prompt: A data preparation job writes 40,000 small JSON files per second into one S3 prefix and many writes fail with HTTP 503 Slow Down. Which TWO changes address the cause?
type: multi
choices:
  - text: Write fewer, larger objects by batching records
    correct: true
  - text: Spread writes across multiple prefixes, for example by a hash or date
    correct: true
  - text: Enable S3 Versioning
    why: Versioning adds versions; it does not raise request rates.
  - text: Switch the bucket to S3 Glacier Deep Archive
  - text: Enable S3 Transfer Acceleration
    why: Acceleration helps long-distance uploads, not request rates within a prefix.
explanation: S3 throughput scales per prefix. Batching reduces requests and more prefixes multiply the available rate; retries with backoff handle the remaining bursts.
```

## Catalog, query and govern

Files in S3 become tables through the **AWS Glue Data Catalog**, a Hive-compatible metastore
shared by Athena, Glue ETL, Amazon EMR, Redshift Spectrum and SageMaker AI Data Wrangler.

- **Glue crawlers** scan S3 prefixes (and JDBC sources), infer schemas and partitions and keep
  the catalog current. You can also define tables yourself, with Terraform, CloudFormation or
  the API, when you know the schema.
- **Amazon Athena** runs SQL directly on the cataloged files, serverless, billed per byte
  scanned. It is the quickest way to explore data and to build training sets with
  `CREATE TABLE AS SELECT` (CTAS), which writes the result as Parquet.
- **AWS Lake Formation** centralizes permissions on catalog resources: grant a role access to
  a database, table, specific columns, rows (data filters) or cells, and integrated engines
  enforce it. Use it when different teams must see different slices of the same data.

## Storage for training jobs

Where the data sits when a training job reads it matters as much as the format:

| Option | How it works | Choose it when |
|---|---|---|
| **S3, File mode** | SageMaker AI downloads the channel to the instance's EBS volume before training | Small to medium datasets; simplest, the default |
| **S3, FastFile mode** | The S3 prefix appears as a file system; data is streamed as it is read | Large datasets read sequentially; training should start right away |
| **S3, Pipe mode** | Data streams through Unix named pipes, sequentially | Built-in algorithms with RecordIO-protobuf; legacy streaming code |
| **Amazon FSx for Lustre** | Parallel file system linked to an S3 bucket, loads objects on first access | Hot datasets read repeatedly by many nodes; highest throughput, lowest latency |
| **Amazon EFS** | Managed NFS shared across instances and Availability Zones | Shared files for Studio users and jobs; data already in EFS |
| **Amazon EBS** | Block volume attached to one instance | Scratch space for a single instance (SageMaker manages it for you) |

```question
id: ing-q-input-mode
prompt: A training job on a 2 TB dataset spends most of its first 30 minutes downloading data in File mode. The script reads files with ordinary Python file APIs, and you do not want to change it. What should you change?
choices:
  - text: Switch the channel to FastFile mode
    correct: true
  - text: Switch the channel to Pipe mode
    why: Pipe mode requires code that reads from named pipes.
  - text: Use a larger instance type
    why: The download time is limited by data transfer, not CPU.
  - text: Convert the data to CSV
explanation: FastFile mode keeps the file interface and streams data from S3 on demand, so training starts immediately.
```

## Extracting data from databases

Pull from operational databases without hurting the applications that use them:

| Source | How to extract for ML |
|---|---|
| Amazon RDS, Aurora | Glue ETL job over JDBC (job bookmarks for incremental loads), a read replica for heavy reads, Aurora zero-ETL integration with Redshift, or export snapshots to S3 as Parquet |
| Amazon DynamoDB | **Export to S3** (full or incremental) from point-in-time recovery, with no read capacity used; DynamoDB Streams for change data capture |
| Amazon Redshift | `UNLOAD` query results to S3 as Parquet, in parallel from all nodes |
| Amazon OpenSearch Service | Query or scroll the index, or use OpenSearch Ingestion pipelines to route data to S3 |
| Amazon DocumentDB, Neptune | Export with native tools or Glue connectors |
| On-premises, other clouds | AWS DataSync for file and object transfers, AWS Storage Gateway, AWS Direct Connect for private bandwidth |

```card
id: ing-c-dynamodb-export
front: How do you copy a large DynamoDB table to S3 without consuming its read capacity?
back: DynamoDB export to S3, which reads from point-in-time recovery data (PITR must be enabled).
```

## Merging data from multiple sources

A training row often combines several sources: an order, the customer's profile at the time of
the order, and the product's attributes. Options, from small to large:

- **In code** with pandas or Polars, for data that fits in memory on one machine.
- **Athena** SQL joins and CTAS over cataloged tables, including federated queries to other
  databases.
- **AWS Glue ETL** jobs (Apache Spark, serverless) that read S3, JDBC and DynamoDB, join, and
  write partitioned Parquet.
- **Amazon EMR** (or EMR Serverless) when you need full Spark, Hive or Presto control at large
  scale.

:::warning Joins and time
When you join a label with features, use the feature values **as they were when the event
happened**, not today's values. Joining today's customer profile to last year's churn label
leaks the future into training. Point-in-time joins are a core feature of SageMaker Feature
Store, covered in the next module.
:::

## Text, images and audio

Diverse data types follow the same principle: store the large objects in S3 and the searchable
facts about them elsewhere.

- Images and video frames in S3, with labels and attributes in a Glue table, DynamoDB or a JSON
  Lines manifest that training jobs read.
- Audio in S3; Amazon Transcribe turns speech into text when the model needs text.
- Scanned documents in S3; Amazon Textract extracts the text, forms and tables.
- Text corpora as JSON Lines or Parquet, one document per record, with metadata fields (source,
  date, language) that later drive filtering and retrieval.

## Troubleshooting capacity and scale

| Symptom | Likely cause | Fix |
|---|---|---|
| S3 `503 Slow Down` | Too many requests on one prefix | More prefixes, fewer and larger objects, retries with backoff |
| DynamoDB `ProvisionedThroughputExceededException` during extraction | Scans compete with the application | Use export to S3, on-demand capacity, or a parallel scan off-peak |
| Glue job slow or out of memory | Too few workers, skewed joins, many small files | More or larger workers (G.2X), repartition, compact files |
| Athena query scans terabytes | CSV or JSON, no partitions | Parquet, partitions, partition projection |
| Training waits on data | File mode on huge data, slow per-file reads | FastFile, FSx for Lustre, larger shards |
| Kinesis throttling | Too few shards or a hot partition key | Next lesson |

```reflect
prompt: A colleague proposes copying the production PostgreSQL database to S3 every night with a full SELECT * from each table. What risks do you see, and what would you suggest instead?
answer: "Full scans of production tables load the database during the export and copy unchanged rows every night. It also moves every column, including personal data that may not be needed. Better: read from a read replica or snapshot export, use a Glue JDBC job with bookmarks (or change data capture) to copy only new and changed rows, select only the needed columns, write partitioned Parquet with encryption, and catalog the result so access can be governed with Lake Formation."
```
