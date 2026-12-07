---
title: Amazon Aurora
minutes: 25
objectives:
  - Describe Aurora's shared, self-healing storage and why its failovers are fast
  - Route traffic with the cluster, reader and custom endpoints
  - Choose Aurora Serverless v2, I/O-Optimized storage, cloning or Backtrack for cost and recovery needs
  - Design multi-Region databases with Aurora Global Database or Aurora DSQL
key_points:
  - Aurora stores six copies of the data across three AZs in a cluster volume that grows automatically (up to 256 TiB)
  - Up to 15 Aurora Replicas share the volume; failover to one typically takes under 30 seconds
  - The cluster endpoint goes to the writer, the reader endpoint balances across replicas, custom endpoints target chosen instances
  - Aurora Serverless v2 scales capacity in fine steps and can pause at zero ACUs — for variable or intermittent workloads
  - Aurora Global Database replicates to up to 10 secondary Regions, typically in under a second, for DR and local reads
pretest: [aurora-storage-copies, aurora-global-dr]
---

**Amazon Aurora** is a MySQL- and PostgreSQL-compatible engine built for the cloud. Applications use
the usual drivers; underneath, Aurora separates compute from storage.

## Storage and replicas

An Aurora **cluster** has one **writer** instance, up to **15 Aurora Replicas**, and one shared
**cluster volume**:

- The volume keeps **six copies** of the data across **three AZs**. It keeps accepting writes if
  two copies are lost and reads if three are, and repairs itself continuously.
- It **grows automatically** — up to 256 TiB — and you pay for what you use.
- Replicas read the **same volume**, so replica lag is usually milliseconds and adding a replica
  does not copy data.
- If the writer fails, Aurora **promotes a replica**, typically in **under 30 seconds**. **Promotion
  tiers** (0–15) decide which replica goes first. With no replica, Aurora creates a new writer,
  which takes longer.
- Automated backups are continuous with point-in-time recovery, and do not affect performance.

```mermaid
flowchart TB
  app[Application] -->|cluster endpoint| w[Writer]
  rpt[Reports] -->|reader endpoint| r1[Replica] & r2[Replica]
  w & r1 & r2 --- vol[(Cluster volume — 6 copies in 3 AZs)]
```

## Endpoints

| Endpoint | Points to | Use for |
|---|---|---|
| **Cluster (writer)** | The current writer, after failovers too | All writes and read-after-write queries |
| **Reader** | Load-balanced across the replicas | Read-only traffic |
| **Custom** | A set of instances you choose | Separating workloads, such as analytics on larger replicas |
| **Instance** | One specific instance | Diagnostics; rarely in applications |

```card
id: c-aurora-endpoints
front: Which Aurora endpoint for writes, for spreading reads, and for analytics on two big replicas?
back: The cluster (writer) endpoint for writes; the reader endpoint for spreading reads; a custom endpoint containing the two big replicas for analytics.
```

## Capacity and cost

- **Aurora Serverless v2** scales capacity in Aurora Capacity Units (ACUs) in fine steps within
  seconds, and can **pause at 0 ACUs** when idle (resuming takes about 15 seconds). Mix serverless
  and provisioned instances in one cluster. Good for variable, unpredictable or intermittent
  workloads — development, test, SaaS tenants, new applications.
- **Storage configurations**: **Aurora Standard** charges per I/O request; **Aurora
  I/O-Optimized** has no I/O charges and higher instance and storage prices — cheaper when I/O is
  more than about a quarter of the Aurora bill.
- **Cloning** creates a new cluster that shares pages with the source (copy-on-write) — quick and
  cheap test copies of production data.
- **Backtrack** (Aurora MySQL) rewinds a cluster in place to an earlier time within minutes, without
  restoring from a backup.

```question
id: aurora-unpredictable
domain: cost
prompt: >-
  A new internal application has unpredictable usage: idle most nights and weekends, with sudden
  peaks during the day. It needs a PostgreSQL-compatible database and the team wants to pay as
  little as possible for idle time without managing capacity. What should they use?
choices:
  - text: Aurora Serverless v2 with a minimum capacity of 0 ACUs
    correct: true
  - text: A provisioned Aurora cluster sized for the peak
    why: You would pay for peak capacity around the clock.
  - text: RDS for PostgreSQL with a scheduled Lambda function that resizes the instance
    why: Resizing restarts the instance and is custom automation to maintain.
  - text: An Aurora cluster with Reserved Instances
    why: Reservations discount steady usage, not idle time.
explanation: Serverless v2 scales with demand and can pause at zero capacity when idle.
```

## Multi-Region

- **Aurora Global Database** has one primary Region and up to **10 secondary Regions**. Storage-level
  replication typically lags **under a second**. Secondary clusters serve **local reads**; with
  **write forwarding** they can also pass writes to the primary. A **switchover** (planned, no data
  loss) or **failover** (unplanned) makes a secondary the new primary, typically in about a minute.
- **Aurora DSQL** (2025) is a serverless, distributed, PostgreSQL-compatible database with
  **active-active** writes in multiple Regions and strong consistency — for applications that must
  write in more than one Region.
- **Aurora PostgreSQL Limitless Database** scales writes horizontally by sharding across many
  instances, for workloads beyond one writer.

:::exam
Aurora keywords: "six copies across three AZs", "up to 15 replicas with fast failover", "reader
endpoint". "RPO of about a second and RTO of about a minute across Regions" → **Aurora Global
Database**. "Unpredictable or intermittent load" → **Aurora Serverless v2**. "Quick copy of
production for testing" → **cloning**. "Undo a bad change in minutes without a restore" →
**Backtrack** (MySQL).
:::

```question
id: aurora-replica-failover
domain: resilient
prompt: >-
  An Aurora MySQL cluster has a writer and no replicas. The business wants the shortest possible
  recovery if the writer instance fails. What should be done?
choices:
  - text: Add an Aurora Replica in another AZ, which Aurora promotes automatically if the writer fails
    correct: true
  - text: Turn on Multi-AZ for the cluster volume
    why: The volume is already spread across three AZs; the missing piece is a standby instance.
  - text: Create a cross-Region read replica
    why: Promoting a cross-Region replica is a manual DR step with a new endpoint.
  - text: Increase the backup retention period
    why: Restoring from backup is far slower than promoting a replica.
explanation: With a replica, Aurora fails over by promotion, typically in under 30 seconds; without one it must create a new writer.
```

```reflect
prompt: Why can an Aurora failover be faster than a Multi-AZ RDS instance failover, and what does the application still have to handle?
answer: >-
  Aurora replicas already read the same shared storage volume, so promotion only switches roles —
  no storage to synchronize or recover — and the cluster endpoint moves to the new writer. The
  application must still reconnect, retry failed transactions and avoid caching DNS for too long.
  RDS Proxy or the AWS JDBC wrapper can hide most of this.
```
