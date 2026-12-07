---
title: Data lakes with S3, Glue, Athena and Lake Formation
minutes: 35
objectives:
  - Design an S3 data lake with zones, columnar formats and partitions
  - Catalog data with Glue crawlers and transform it with serverless Glue jobs
  - Query the lake with Athena and reduce the data each query scans
  - Govern access to the lake centrally with Lake Formation, down to columns and rows
key_points:
  - A data lake keeps raw and curated data in S3 in open formats, so many engines share one copy of the data
  - Parquet or ORC, compression, partitions on common filters and fewer, larger files cut the data Athena scans — and the bill
  - The Glue Data Catalog holds the schemas that Athena, Redshift Spectrum, EMR and Glue jobs use; crawlers fill it automatically
  - Glue ETL jobs are serverless Spark; job bookmarks process only new data and Flex runs non-urgent jobs for less
  - Lake Formation grants database, table, column, row and cell permissions, scales them with LF-tags, and shares data across accounts
pretest: [athena-adhoc-logs, athena-reduce-scan]
labs: [data-lake-catalog]
---

## The data lake

A **data lake** stores all of an organization's data — structured and unstructured, from any
source — in **Amazon S3**, in open formats. Storage is cheap and durable, and it's separate from
compute: Athena, Redshift, EMR, Glue and SageMaker can all work on the same copy of the data,
each scaling on its own.

Data usually moves through **zones**, often separate prefixes or buckets:

- **raw** (or landing) — data exactly as it arrived, never changed, so it can be reprocessed;
  lifecycle rules move it to colder storage classes as it ages;
- **curated** (or processed) — cleaned, deduplicated, in a columnar format and partitioned, ready
  for queries;
- sometimes an **analytics** zone of aggregates built for specific reports.

```mermaid
flowchart LR
  src[Databases, apps,<br/>streams, files] --> raw[(S3 raw zone)]
  raw -->|Glue ETL job| cur[(S3 curated zone<br/>Parquet, partitioned)]
  crawler[Glue crawler] -.->|schemas| cat[Glue Data Catalog]
  cur -.-> cat
  lf{{Lake Formation<br/>permissions}} --- cat
  cat --> athena[Athena]
  cat --> rs[Redshift]
  cat --> emr[EMR]
  athena --> qs[Quick Sight dashboards]
```

### Making the lake fast and cheap to query

Query engines on S3 pay — in time, and for Athena in money — for the bytes they read. Four
habits keep that small:

1. **Columnar formats.** **Parquet** and **ORC** store each column separately with statistics, so
   a query reads only the columns it selects and skips blocks that can't match. Compared with
   CSV or JSON, scans often shrink by 80–90 %.
2. **Compression.** Snappy, ZSTD or GZIP shrink files further; Parquet and ORC compress well.
3. **Partitions.** Store data in folders by the columns queries filter on, usually date:
   `curated/orders/order_date=2026-12-01/`. A query with `WHERE order_date = '2026-12-01'` reads
   one folder instead of all of them.
4. **Right-sized files.** Thousands of tiny files slow every engine down. Aim for files of
   roughly 128 MB or more, and compact small files written by streams.

**Apache Iceberg** tables add database features to files in S3: ACID transactions, row-level
updates and deletes, schema evolution and time travel to earlier versions. **Amazon S3 Tables**
store Iceberg tables in **table buckets**, which compact files and clean up old snapshots
automatically and handle far more requests per second than general purpose buckets.

## AWS Glue

**The Glue Data Catalog** is the lake's central metadata store: **databases** and **tables**
with their schemas, formats, S3 locations and partitions. Athena, Redshift Spectrum, EMR, Glue
jobs and Lake Formation all use it, so a table defined once can be queried everywhere.

**Crawlers** connect to a data store (S3, JDBC databases, DynamoDB), infer the schema and
partitions, and create or update tables in the catalog. Run them on a schedule or after new
data arrives, and use **incremental crawls** (new folders only) for large, growing datasets. For
data with a known, stable layout you can define the table yourself, as in the lab.

**ETL jobs** run serverless **Apache Spark** (or plain Python) code that you write or build
visually in **Glue Studio**, paid per DPU-hour:

- **Job bookmarks** remember what a job has already processed, so each run handles only new data
  instead of everything again.
- The **Flex** execution class runs non-urgent jobs, such as nightly batches, on spare capacity
  for about a third less.
- **Triggers** and **workflows** chain crawlers and jobs; **streaming ETL** jobs read from Kinesis
  or Kafka continuously.

**Glue DataBrew** prepares data visually, with hundreds of ready-made transformations and no
code, for analysts and data scientists. **Glue Data Quality** checks data against rules (no
missing IDs, totals greater than zero) and can stop bad data from reaching the curated zone.

**AWS Data Exchange** lets you find and subscribe to third-party datasets, such as market data,
weather or demographics, delivered as files to S3, as Redshift tables or through APIs, and lets
you license your own data to others. **AWS Data Pipeline**, an older service that scheduled data
movement, no longer accepts new customers: use Glue workflows, Step Functions, or **Amazon MWAA**
(managed Apache Airflow) instead.

## Amazon Athena

**Athena** runs **serverless SQL** queries directly on data in S3, using the tables in the Glue
Data Catalog. There is nothing to provision: you pay for the data each query scans (about 5 US
dollars per TB, with a 10 MB minimum per query), or for dedicated capacity if you run queries
all day. Results are written to S3.

- **Workgroups** separate teams or applications, enforce where results go and how they are
  encrypted, and set **data usage limits** per query and per workgroup, so one careless
  `SELECT *` can't run up the bill.
- **Partition projection** calculates partitions from table settings instead of looking them up
  in the catalog: faster planning for tables with many partitions, and new partitions need no
  crawler or `MSCK REPAIR TABLE`.
- **CTAS** (`CREATE TABLE AS SELECT`) and `INSERT INTO` convert and partition data, for example
  CSV logs into Parquet, without another service.
- **Federated queries** use Lambda-based connectors to query DynamoDB, RDS, CloudWatch Logs and
  other sources with the same SQL, and join them with S3 data.

```question
id: athena-cost-controls
domain: cost
prompt: >-
  Several teams query a shared data lake with Amazon Athena. Last month an analyst's query
  scanned the full 400 TB clickstream table repeatedly and cost thousands of dollars. The
  company wants to cap how much data a single query, and each team per day, can scan. What
  should a solutions architect do?
choices:
  - text: Create an Athena workgroup per team with a per-query data usage limit and a daily workgroup limit
    correct: true
  - text: Turn on S3 Requester Pays on the data lake bucket
    why: Requester Pays shifts S3 request and transfer charges, not Athena's per-TB scanning charges.
  - text: Set an AWS Budgets alert on the Athena service
    why: A budget alert notifies after the spending; it doesn't stop a query.
  - text: Move the clickstream table to S3 Glacier Flexible Retrieval
    why: Athena can't query objects in Glacier storage classes without restoring them first.
explanation: >-
  The per-query limit cancels any query that scans more than its threshold. Workgroup-wide limits
  over a period, such as a day, raise an alarm through SNS, which can notify the team or run a
  Lambda function that disables the workgroup.
```

:::exam Exam tip
*"Run SQL queries on data in S3, serverless, pay per query"* → **Athena**. *"Make Athena queries
faster or cheaper"* → **Parquet or ORC**, **compression**, **partitioning** by the filtered
columns, fewer larger files. *"Discover the schema automatically"* → **Glue crawler**.
*"Serverless ETL"* → **Glue jobs**; *"prepare data visually without code"* → **Glue DataBrew**.
:::

## AWS Lake Formation

IAM policies and bucket policies control access to S3 objects, not to the tables, columns and
rows inside them. **Lake Formation** adds that layer, centrally, for the whole lake:

- **Grants** on catalog databases and tables — like `GRANT SELECT` in a database — down to
  **columns** (hide `customer_email`), **rows** and **cells** with **data filters** (analysts in
  Germany see only German orders).
- **LF-tags** — tag databases, tables and columns (for example `sensitivity = pii`,
  `domain = sales`) and grant permissions on tag expressions, so a new table tagged
  `domain = sales` is covered without a new grant.
- **Registered locations** — Lake Formation vends temporary credentials for registered S3
  locations to the engines that query them (Athena, Redshift Spectrum, EMR, Glue, Quick Sight),
  so analysts don't need S3 permissions of their own.
- **Cross-account sharing** — share databases and tables with other accounts (through AWS RAM)
  without copying data: the basis for a **data mesh**, where domain teams own their data and a
  central catalog governs access.
- **Auditing** — every grant and data access is logged in CloudTrail.

For backward compatibility, accounts start with a default that gives the special principal
`IAM_ALLOWED_PRINCIPALS` full access to new databases and tables, so IAM policies alone decide.
Turning that default off — and creating databases afterwards, as in the lab — puts Lake
Formation in charge.

```card
id: c-lake-formation
front: What does Lake Formation add to IAM and S3 permissions?
back: Central grants on Data Catalog databases, tables, columns, rows and cells (data filters); LF-tags to grant by classification at scale; temporary credentials for registered S3 locations so users need no S3 permissions; cross-account sharing without copies; one audit trail in CloudTrail.
```

```card
id: c-athena-cost
front: How do you make Athena queries cheaper and faster?
back: Convert to Parquet or ORC, compress, partition by the columns queries filter on (with partition projection for many partitions), compact small files, select only needed columns — and cap spending with workgroup data usage limits.
```

```reflect
prompt: >-
  Analysts query a 30 TB table of JSON web logs in S3 with Athena, usually for the last seven
  days and a handful of fields. Queries take minutes and the monthly bill keeps growing. What would
  you change, and in what order?
answer: >-
  First, make each query read less: rewrite the logs as compressed Parquet (a Glue job, Athena
  CTAS, or Firehose's format conversion for new data), partitioned by date — a query on the last
  seven days of five fields then reads a small fraction of what it reads today. Use partition
  projection on the date so new days are queryable without crawlers, and compact the small files.
  Then cap the risk: put teams in Athena workgroups with data usage limits. Finally, apply
  lifecycle rules so old raw JSON moves to colder storage classes, keeping it for reprocessing.
```
