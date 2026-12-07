---
title: Data warehousing, big data, search and dashboards
minutes: 30
objectives:
  - Design a Redshift data warehouse, provisioned or serverless, that integrates with the data lake
  - Run big data frameworks cost-effectively on EMR clusters, EMR Serverless or EMR on EKS
  - Choose OpenSearch Service for search and log analytics, and Quick Sight for dashboards
  - Pick the right analytics service for a workload
key_points:
  - Redshift is a columnar data warehouse for complex SQL analytics; RA3 and RG nodes scale compute and storage separately, and Redshift Serverless bills only while queries run
  - Redshift Spectrum and the data lake query engine read S3 data in place; zero-ETL integrations replicate Aurora, RDS and DynamoDB data without pipelines
  - EMR runs Spark, Hive, Trino and other frameworks; keep data in S3, run task nodes on Spot, and shut transient clusters down after the job
  - OpenSearch Service handles full-text search, log analytics and vector search; Quick Sight builds dashboards for business users
pretest: [redshift-bi-warehouse, emr-hadoop-migration]
---

## Amazon Redshift

**Redshift** is a fully managed, **columnar**, massively parallel **data warehouse**: it runs
complex SQL analytics — joins and aggregations over billions of rows — for reporting and BI
tools. It is built for analytics (OLAP), not for the many small transactions of an application
database (OLTP), which belong in RDS, Aurora or DynamoDB.

**Deployment options:**

- **Provisioned clusters** — a leader node plans queries and compute nodes run them in parallel.
  **RA3** nodes, and the newer Graviton-based **RG** nodes, keep data in **Redshift Managed
  Storage** backed by S3, with a local SSD cache, so compute and storage scale separately. Reserve
  nodes for one or three years to cut the price of steady workloads.
- **Redshift Serverless** — no clusters: capacity is measured in Redshift Processing Units
  (RPUs), from a base of 4 RPUs, scales automatically, and is billed per second only while
  queries run. Ideal for intermittent, unpredictable or new workloads.

**Working with the rest of the data:**

- **Redshift Spectrum** queries data in S3 through external tables in the Glue Data Catalog, and
  joins it with warehouse tables: keep recent, hot data in Redshift and years of history in the
  lake. RG nodes run such queries with a built-in data lake engine instead.
- **Zero-ETL integrations** replicate data from **Aurora**, **RDS for MySQL**, **DynamoDB** and
  applications such as Salesforce into Redshift within seconds, with no pipelines to build.
  **Streaming ingestion** reads Kinesis data streams and MSK topics directly.
- **Data sharing** gives other Redshift warehouses, in the same or other accounts, live read
  access to data without copying it.
- **Federated queries** read live data from RDS and Aurora PostgreSQL and MySQL.

**Performance:** columnar storage and compression, **sort keys** (to skip blocks) and
**distribution styles** (to place joined rows on the same node), **materialized views**, a result
cache, and **concurrency scaling**, which adds capacity automatically when many users query at
once.

**Resilience:** automated incremental snapshots to S3 (kept 1 to 35 days) and manual snapshots;
**cross-Region snapshot copy** for disaster recovery; and **Multi-AZ** deployments for RA3,
which keep capacity in two AZs and fail over automatically.

:::exam Exam tip
*"Complex SQL analytics and BI on large amounts of structured data"* → **Redshift**.
*"Query historical data in S3 together with the warehouse, without loading it"* → **Redshift
Spectrum**. *"Analytics on Aurora data in near real time without building ETL"* → **zero-ETL
integration**. *"Unpredictable or occasional analytics, no capacity management"* → **Redshift
Serverless**. *"Ad hoc queries on S3, no warehouse at all"* → **Athena**.
:::

## Amazon EMR

**EMR** runs open-source big data frameworks — **Apache Spark**, Hive, Trino, HBase, Flink and
more — as a managed service. It fits teams that need these frameworks and their tuning options,
or that move existing Hadoop and Spark jobs from on premises.

An EMR cluster on EC2 has three kinds of nodes:

| Node | Role | Purchasing advice |
|---|---|---|
| **Primary** | Coordinates the cluster | On-Demand (or Reserved / Savings Plans for long-running clusters) |
| **Core** | Runs tasks and stores HDFS data | On-Demand: losing one can lose HDFS data |
| **Task** | Runs tasks only, no HDFS | **Spot**: interruptions only slow the job down |

Keep data in **S3** rather than HDFS: then clusters can be **transient** — started for a job and
terminated when it finishes — and several clusters share the same data. **Instance fleets** mix
instance types and Spot and On-Demand capacity, **managed scaling** resizes the cluster with the
load, and an **auto-termination policy** shuts idle clusters down.

- **EMR Serverless** runs Spark and Hive jobs without clusters, billed for the resources each job
  uses.
- **EMR on EKS** runs Spark jobs on an existing Amazon EKS cluster, next to other containers.

```question
id: emr-task-nodes-spot
type: multi
domain: cost
prompt: >-
  A company runs a long-running Amazon EMR cluster for Spark jobs that read and write data in
  Amazon S3. The workload varies through the day and the jobs can tolerate slowdowns, but the
  cluster must not lose data or fail. Which TWO actions reduce cost the MOST while meeting these
  requirements? (Choose TWO.)
choices:
  - text: Run the task nodes on Spot Instances, with managed scaling to add task capacity under load
    correct: true
  - text: Cover the always-on primary and core nodes with a Savings Plan or Reserved Instances
    correct: true
  - text: Run the primary and core nodes on Spot Instances
    why: Losing the primary node ends the cluster, and losing core nodes can lose HDFS data.
  - text: Store all job data in HDFS on the core nodes instead of S3
    why: HDFS needs more core nodes and ties the data to the cluster; S3 is cheaper and lets clusters scale freely.
  - text: Replace the cluster with one large EC2 instance running Spark
    why: Loses parallelism and resilience; jobs would take far longer.
explanation: >-
  Task nodes hold no data, so Spot interruptions only slow jobs down. The nodes that always run
  are cheapest with a commitment.
```

## Amazon OpenSearch Service

**OpenSearch Service** runs OpenSearch (and older Elasticsearch versions) for **full-text
search** — a product catalog with relevance ranking, typo tolerance and facets — **log and
observability analytics** with OpenSearch Dashboards, and **vector search** for generative AI
applications.

- **Domains** spread data nodes across two or three AZs, with dedicated cluster manager nodes
  for stability. **UltraWarm** and **cold** storage keep older log data on cheaper, S3-backed
  tiers.
- **OpenSearch Serverless** scales collections for search, time series or vectors without
  managing nodes.
- **OpenSearch Ingestion** pipelines receive, transform and load data; **zero-ETL integrations**
  keep an index in sync with a DynamoDB table, or query S3 and CloudWatch Logs in place.

A common pattern: DynamoDB holds the products, and a zero-ETL integration (or DynamoDB Streams
with Lambda) keeps an OpenSearch index up to date for search.

## Quick Sight

**Quick Sight** (Amazon QuickSight until 2025, now the BI part of the Quick suite) builds
interactive **dashboards and reports** for business users, serverless. It connects to Athena,
Redshift, RDS, Aurora, S3 and SaaS sources; the **SPICE** in-memory engine imports data for fast
dashboards; **row-level security** shows each user only their rows; dashboards can be
**embedded** in applications; and users can ask questions in natural language. Pricing is per
user, with readers paying far less than authors.

## Choosing an analytics service

| You need to… | Use |
|---|---|
| Run ad hoc SQL on files in S3, serverless | **Athena** |
| Run complex, frequent SQL analytics and BI on structured data | **Redshift** (provisioned or Serverless) |
| Run Spark, Hive or other big data frameworks, or migrate Hadoop | **EMR** (on EC2, Serverless or on EKS) |
| Run serverless ETL and catalog the data | **Glue** |
| Search text, analyze logs, or search vectors | **OpenSearch Service** |
| Show dashboards to business users | **Quick Sight** |
| Analyze streams in real time | **Managed Service for Apache Flink** |
| Govern access to the lake | **Lake Formation** |

```card
id: c-emr-nodes
front: EMR primary, core and task nodes — which can be Spot?
back: Primary coordinates the cluster and core nodes store HDFS data, so keep them On-Demand (or committed for long-running clusters). Task nodes only compute, so run them on Spot. Keep data in S3 so clusters can be transient.
```

```card
id: c-redshift-lake
front: Redshift Spectrum, zero-ETL, data sharing or federated query?
back: Spectrum — query S3 data in place and join it with warehouse tables. Zero-ETL — replicate Aurora, RDS, DynamoDB or SaaS data into Redshift continuously, no pipelines. Data sharing — live access to another warehouse's data without copies. Federated query — read live rows from RDS or Aurora.
```

```reflect
prompt: >-
  A company moves an on-premises Hadoop cluster of 40 nodes to AWS. Each night Spark jobs run for
  about four hours; during the day analysts run a few Hive queries. The data is 300 TB in HDFS.
  How would you design it for the lowest cost?
answer: >-
  Move the data from HDFS to S3 (as Parquet, partitioned), cataloged in the Glue Data Catalog.
  Then nothing needs to run all day: the nightly Spark jobs run on a transient EMR cluster — or
  EMR Serverless — that terminates when they finish, with task nodes on Spot and Graviton instances.
  The analysts' daytime queries go to Athena on the same tables, paid per query, instead of a
  cluster kept up for them. Compared with 40 always-on nodes, the company pays for a few hours of
  compute per day and for S3 storage.
```
