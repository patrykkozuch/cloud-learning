---
title: High availability and read scaling
minutes: 25
objectives:
  - Compare Multi-AZ DB instances, Multi-AZ DB clusters and read replicas by purpose, replication and failover
  - Scale reads with read replicas and protect against regional failure with cross-Region replicas
  - Use RDS Proxy to pool connections and speed up failovers
  - Upgrade and change databases safely with Blue/Green Deployments
key_points:
  - Multi-AZ DB instance — a synchronous standby in another AZ, not readable, automatic failover in about 1 to 2 minutes behind the same endpoint
  - Multi-AZ DB cluster — a writer and two readable standbys in three AZs, failover typically under 35 seconds (MySQL and PostgreSQL)
  - Read replicas — asynchronous copies for read scaling (up to 15), in other AZs or Regions, promotable to standalone databases for DR
  - Multi-AZ is for availability, read replicas are for scaling reads — exam questions hinge on that difference
  - RDS Proxy pools connections (ideal for Lambda), reduces failover time, and can enforce IAM authentication
pretest: [rds-multi-az-vs-replica, rds-proxy-lambda]
labs: [rds-ha]
---

## Multi-AZ: surviving an AZ failure

A **Multi-AZ DB instance** deployment keeps a **standby** instance in another AZ and replicates
to it **synchronously**: a write is committed only when both copies have it. If the primary or
its AZ fails — or during patching and instance class changes — RDS **fails over** automatically:
it points the instance's DNS name at the standby, typically within **one to two minutes**. The
application keeps the **same endpoint**; it must reconnect, and should not cache DNS for long.

The standby **does not serve reads**. Multi-AZ is about availability and durability, not
performance.

A **Multi-AZ DB cluster** (MySQL and PostgreSQL) has a **writer and two readable standbys**, each in
a different AZ. Replication is semi-synchronous (one standby must acknowledge each commit), commit
latency is lower than with a Multi-AZ instance, failover is typically **under 35 seconds**, and the
standbys serve reads through a **reader endpoint**.

```mermaid
flowchart LR
  app[Application] -->|writes and reads| p[(Primary<br/>AZ a)]
  p -- synchronous --> s[(Standby<br/>AZ b)]
  p -. asynchronous .-> r1[(Read replica<br/>AZ c)]
  p -. asynchronous .-> r2[(Cross-Region<br/>read replica)]
  rep[Reports] --> r1
```

## Read replicas: scaling reads

A **read replica** is a copy that the source updates **asynchronously**, so it can lag behind
(watch the `ReplicaLag` metric). You can create up to **15** for MySQL, MariaDB, PostgreSQL and SQL
Server (5 for Oracle), in the same AZ, another AZ or **another Region**. Each has **its own
endpoint**: the application must send read-only queries — reports, dashboards, searches — there.

- A replica can itself be Multi-AZ.
- **Promoting** a replica turns it into a standalone, writable instance; replication stops for
  good. A **cross-Region replica** promoted during a regional outage is a common DR design.
- The source needs **automated backups** turned on.
- Replicas in the same Region don't pay for replication data transfer; cross-Region replicas do.

```card
id: c-rds-multiaz-vs-replica
front: Multi-AZ or read replica?
back: Multi-AZ — availability. Synchronous standby, automatic failover, same endpoint, standby not readable (except Multi-AZ DB clusters). Read replica — read scaling. Asynchronous, own endpoint, up to 15, cross-Region possible, manual promotion.
```

```question
id: rds-reporting-load
domain: performant
prompt: >-
  Analysts run long reporting queries against an RDS for MySQL Multi-AZ instance during business
  hours, and order processing slows down. Reports may show data that is a few seconds old. What
  should be done?
choices:
  - text: Create a read replica and point the reporting tool at the replica's endpoint
    correct: true
  - text: Send the reporting queries to the Multi-AZ standby
    why: The standby of a Multi-AZ DB instance cannot serve reads.
  - text: Enable storage autoscaling
    why: Storage size is not the bottleneck; query load is.
  - text: Increase the backup retention period
    why: Backups do not affect query capacity.
explanation: Read replicas take read-only work off the primary; slight replication lag is acceptable for reports.
```

## RDS Proxy

Applications that open many short-lived connections — **AWS Lambda** functions above all — can
exhaust a database's connection limit. **RDS Proxy** is a managed, highly available connection
pool between the application and the database:

- It reuses a small number of database connections for many clients.
- It keeps client connections open during a failover and sends them to the new primary,
  cutting failover time (by up to 66% for RDS and Aurora).
- It reads database credentials from **Secrets Manager** and can require **IAM authentication**
  and TLS from clients.

## Changing a database safely

- **Blue/Green Deployments** create a synchronized copy (green) of the production database
  (blue). You upgrade or change green — a major version, a parameter, a schema — test it, then
  **switch over**, typically in under a minute, without changing endpoints.
- **Storage autoscaling** grows storage when it runs low, up to a maximum you set.
- Changing the **instance class** restarts the instance; with Multi-AZ, RDS changes the standby
  first and fails over, so the outage is only the failover.

:::exam
"Automatic failover", "no data loss", "survive an AZ outage" → **Multi-AZ**. "Read-heavy",
"reporting", "offload reads" → **read replicas**. "Failover in under 35 seconds with readable
standbys" → **Multi-AZ DB cluster**. "Lambda exhausts connections" → **RDS Proxy**. "Disaster
recovery in another Region" → **cross-Region read replica** (promote it) or cross-Region backups.
:::

```question
id: rds-failover-endpoint
domain: resilient
prompt: >-
  An application connects to an RDS for PostgreSQL Multi-AZ DB instance. What must the
  application do to keep working after an automatic failover?
choices:
  - text: Reconnect to the same DB instance endpoint, which RDS now points at the new primary
    correct: true
  - text: Switch to the standby's own endpoint
    why: A Multi-AZ standby has no separate endpoint; the instance endpoint moves.
  - text: Promote the standby manually
    why: RDS fails over automatically.
  - text: Restore the latest snapshot
    why: The synchronous standby already has every committed transaction.
explanation: Failover updates the DNS record of the instance endpoint; applications only need to reconnect.
```

```reflect
prompt: A team says "we have three read replicas, so we are highly available". What is missing from that argument, and what would you add?
answer: >-
  Read replicas are asynchronous and do not fail over automatically: if the primary's AZ fails,
  someone must promote a replica (losing any writes it had not received) and repoint the
  application to a new endpoint. For availability, make the primary Multi-AZ (or use a Multi-AZ
  DB cluster or Aurora), and keep the replicas for read scaling — or as cross-Region DR copies.
```
