---
title: Amazon DynamoDB
minutes: 30
objectives:
  - Choose partition keys, sort keys and secondary indexes from an application's access patterns
  - Pick on-demand or provisioned capacity, and understand throttling and hot partitions
  - Protect and extend tables with point-in-time recovery, TTL, Streams and global tables
  - Know when DynamoDB is the wrong choice
key_points:
  - DynamoDB is a serverless key-value and document database with single-digit millisecond latency at any scale
  - Design for access patterns — a Query needs the partition key; a Scan reads the whole table
  - LSIs share the partition key and must be created with the table; GSIs have their own keys and can be added at any time
  - On-demand capacity suits unknown or spiky traffic; provisioned with auto scaling is cheaper for steady, predictable load
  - Streams feed Lambda with item changes; TTL deletes expired items for free; global tables replicate across Regions
pretest: [ddb-query-vs-scan, ddb-capacity-mode]
labs: [dynamodb-access-patterns]
---

**Amazon DynamoDB** is a serverless NoSQL database: no instances to size, no patching, data
stored across three AZs, and consistent single-digit millisecond latency from a handful of
requests to millions per second. You create **tables** of **items** (up to 400 KB each) made of
**attributes**; only the key attributes are fixed.

## Keys and access patterns

Every item has a **primary key**:

- a **partition key** alone (simple key), or
- a **partition key + sort key** (composite key): items with the same partition key are stored
  together, ordered by the sort key.

DynamoDB hashes the partition key to place items on partitions. Reads are efficient when they
name the partition key:

| Operation | Reads | Use |
|---|---|---|
| `GetItem` | One item by its full key | Lookups |
| `Query` | Items with one partition key, optionally a sort key range | "Orders of customer c in November" |
| `Scan` | Every item in the table, then filters | Rare exports and maintenance — slow and expensive at scale |

So you design a table from its **access patterns**, not from entities and joins. When a pattern
needs another key, add an index:

- A **local secondary index (LSI)** keeps the partition key and adds another sort key. It must be
  defined **when the table is created**, and limits each partition key value to 10 GB.
- A **global secondary index (GSI)** has its own partition and sort key (each can combine up to
  four attributes), can be added or removed **at any time**, and has its own capacity. GSI reads
  are eventually consistent.
- An index stores a **projection**: keys only, chosen attributes, or all attributes. Smaller
  projections cost less storage and write capacity.

:::exam
A choice that "scans the table" is almost always wrong for a frequent query. "Query by an
attribute that isn't the key" → **add a GSI**. "Alternative sort order for the same partition
key, decided at table creation" → **LSI**. A **hot partition** (one key value takes most traffic
— a celebrity, a status like `PENDING`) is fixed with a higher-cardinality key or write
sharding, not with more capacity.
:::

```question
id: ddb-gsi-new-pattern
prompt: >-
  A DynamoDB table of support tickets has the partition key ticket_id. A new dashboard must list
  all tickets assigned to an agent, newest first, thousands of times a day. What is the MOST
  efficient solution?
choices:
  - text: Add a global secondary index with partition key agent_id and sort key created_at, and query it
    correct: true
  - text: Scan the table with a filter on agent_id
    why: Every scan reads the whole table, so cost and latency grow with the table.
  - text: Add a local secondary index on agent_id
    why: LSIs keep the table's partition key, and can only be created with the table.
  - text: Export the table to S3 every hour and query it with Athena
    why: Stale data and far too slow for an interactive dashboard.
explanation: A GSI gives the table a new key to query by, and can be added to an existing table.
```

## Capacity

- **On-demand**: pay per read and write request, no planning; a table instantly handles up to
  double its previous peak and keeps adapting. Best for new, spiky or unpredictable workloads.
- **Provisioned**: set read capacity units (RCUs) and write capacity units (WCUs), usually with
  **auto scaling** between a minimum and maximum. Cheaper for steady, predictable traffic, and
  can be reserved. Requests above capacity are **throttled** (after burst credit is used).

One RCU is one strongly consistent read per second of up to 4 KB (or two eventually consistent
reads); one WCU is one write per second of up to 1 KB. **Transactions** (`TransactWriteItems`,
`TransactGetItems`) give all-or-nothing changes across up to 100 items, at twice the cost.

## Protection and integration

- **Point-in-time recovery** restores to any second of the recovery period (up to 35 days) — into
  a **new table**. **On-demand backups** and **AWS Backup** keep long-term copies.
- **Time to Live (TTL)** deletes items after the epoch time in a chosen attribute — sessions,
  drafts, temporary data — without consuming write capacity.
- **DynamoDB Streams** records item changes for 24 hours, in order per item. **AWS Lambda** reads
  them to react to changes: send emails, update aggregates, replicate. **Kinesis Data Streams for
  DynamoDB** is the alternative for longer retention and more consumers.
- **Encryption at rest** is always on — with an AWS owned key (default), the AWS managed key or a
  customer managed key.
- **VPC gateway endpoints** keep traffic from private subnets off the internet. IAM policies can
  restrict access down to items and attributes (`dynamodb:LeadingKeys`).

## Global tables

**Global tables** replicate a table to other Regions where every replica accepts reads and
writes (**active-active**). By default replication is asynchronous, usually within a second,
and concurrent writes to the same item resolve as last writer wins. **Multi-Region strong
consistency** (2025) makes writes visible in all Regions before they succeed — an RPO of zero
for the highest resilience, at the cost of higher write latency.

```card
id: c-ddb-lsi-gsi
front: LSI or GSI?
back: LSI — same partition key, another sort key, created only with the table, strongly consistent reads possible, 10 GB per partition key value. GSI — any key, added any time, its own capacity, eventually consistent reads.
```

```question
id: ddb-ttl-sessions
domain: cost
prompt: >-
  An application stores user sessions in DynamoDB. Sessions are useless after 24 hours, and a
  nightly job that deletes them consumes a lot of write capacity. What is the MOST
  cost-effective way to remove expired sessions?
choices:
  - text: Write an expiry epoch time to each item and enable TTL on that attribute
    correct: true
  - text: Run the cleanup job more often
    why: Same writes, just spread out.
  - text: Use a Scan with a filter expression to find and delete old sessions
    why: Scans read the entire table and still consume capacity for deletes.
  - text: Create a new table every day and drop yesterday's
    why: Complex, and sessions crossing midnight would be lost.
explanation: TTL deletes expired items in the background without consuming write capacity.
```

## When not to use DynamoDB

Ad hoc queries with joins and aggregates over many entities, reporting across the whole data
set, or strict relational constraints point to **RDS or Aurora** (or to analytics services fed
by an export). Items over 400 KB belong in **S3**, with a pointer in DynamoDB.

```reflect
prompt: A team wants to move an e-commerce application from Aurora to DynamoDB "for scale". What would you ask them before agreeing?
answer: >-
  Which access patterns the application has, and whether they are known and stable — DynamoDB
  needs them designed into keys and indexes up front. Whether they rely on joins, ad hoc queries
  or reports across all data, which DynamoDB does not do well. What their real scale problem is —
  Aurora with read replicas, caching or a bigger writer may be enough. And how they will migrate
  and test the new data model, since it changes application code.
```
