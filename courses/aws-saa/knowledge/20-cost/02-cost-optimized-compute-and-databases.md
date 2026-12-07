---
title: Cost-optimized compute and databases
minutes: 35
objectives:
  - Right-size and schedule compute before committing to it
  - Combine On-Demand, Savings Plans, Reserved Instances and Spot for a workload's baseline, peaks and flexible work
  - Choose cost-effective compute platforms, from Graviton instances to Lambda and Fargate
  - Lower database costs with the right engine, capacity mode, commitments and caching
key_points:
  - Right-size and turn off what isn't used first; commit only to the steady baseline that remains
  - Cover the baseline with Savings Plans or Reserved Instances, peaks with On-Demand, and interruptible work with Spot
  - Compute Savings Plans cover EC2, Fargate and Lambda anywhere; Database Savings Plans cover most managed databases for one year; reserved nodes and capacity exist for RDS, ElastiCache, Redshift, OpenSearch and DynamoDB
  - Graviton instances usually give better price-performance; serverless pays only for use and suits spiky or idle workloads
  - Aurora Serverless v2 and DynamoDB on-demand fit variable load; provisioned capacity with auto scaling and commitments fits steady load; caches cut database load
pretest: [commitment-baseline-peaks, dynamodb-capacity-mode-cost]
---

## The order of operations

Buying commitments for oversized or idle resources locks in waste. Work through the levers in
order:

1. **Turn off what isn't needed**: idle instances, unattached volumes, old snapshots, unused
   Elastic IP addresses, forgotten test environments.
2. **Right-size** with Compute Optimizer and CloudWatch metrics (including memory from the
   CloudWatch agent): many instances run at 10–20% CPU.
3. **Schedule** non-production: development instances that run 50 hours a week instead of 168 cost
   about 70% less. EventBridge Scheduler or the **Instance Scheduler on AWS** solution stop and
   start EC2 and RDS on a timetable; RDS instances can be stopped for up to 7 days at a time.
4. **Match capacity to demand** with Auto Scaling, and choose the right platform (below).
5. **Commit** to the steady **baseline** that remains.

```mermaid
flowchart TB
  load[Hourly usage] --> base[Steady baseline, 24/7]
  load --> peak[Daytime and seasonal peaks]
  load --> flex[Interruptible, flexible work:<br/>batch, CI, rendering, analytics]
  base --> sp[Savings Plans or<br/>Reserved Instances]
  peak --> od[On-Demand, with Auto Scaling]
  flex --> spot[Spot Instances]
```

## Commitments

**Savings Plans** commit to a **$/hour** spend for one or three years:

| Plan | Applies to | Discount |
|---|---|---|
| **Compute Savings Plans** | EC2 in any family, size, OS, tenancy and Region; **Fargate**; **Lambda** | Up to 66% |
| **EC2 Instance Savings Plans** | One instance family in one Region (any size, OS, AZ) | Up to 72% |
| **Database Savings Plans** | Aurora, RDS, DynamoDB, ElastiCache, DocumentDB, Neptune, Keyspaces, Timestream, OpenSearch Service and DMS, across engines, families, sizes and Regions; 1 year, no upfront | Up to 35% |
| **SageMaker AI Savings Plans** | SageMaker AI instance usage | Up to 64% |

**Reserved Instances** reserve specific attributes instead: EC2 (Standard or Convertible, and
**zonal RIs** that also reserve capacity in an AZ), **RDS**, **ElastiCache** and **OpenSearch**
reserved instances, **Redshift** reserved nodes, and **DynamoDB reserved capacity** for
provisioned tables. To reserve EC2 **capacity** without a term, use **On-Demand Capacity
Reservations** — and cover them with a Savings Plan for the discount.

Savings Plans and RIs apply automatically to matching usage and are **shared across the accounts**
of an organization. Watch **utilization** (unused commitment is wasted money) and **coverage**
(on-demand usage that a commitment could cover) in Cost Explorer or with budgets.

```question
id: sp-database-flexible
prompt: >-
  A company runs a steady fleet of RDS for PostgreSQL and Aurora instances and plans to move some
  databases from RDS to Aurora, and some workloads to another Region, during the next year. It
  wants a discount that keeps applying through these changes, without paying upfront. What should
  it buy?
choices:
  - text: A one-year Database Savings Plan
    correct: true
  - text: RDS Reserved Instances for each current instance
    why: They're tied to an engine, instance class and Region, so moves leave them unused.
  - text: A Compute Savings Plan
    why: Compute Savings Plans cover EC2, Fargate and Lambda, not managed databases.
  - text: Spot Instances for the databases
    why: Managed databases don't run on Spot capacity.
explanation: >-
  Database Savings Plans apply across supported engines, instance families, sizes, deployment
  options and Regions, for a $/hour commitment over one year with no upfront payment.
```

## Spot Instances

**Spot** uses spare EC2 capacity for up to 90% off, with a **two-minute interruption notice**
(and an earlier **rebalance recommendation**). It suits work that can stop and resume: batch jobs
that checkpoint, CI builds, rendering, big data clusters (EMR task nodes), containers, and
stateless web servers behind a load balancer. Make it reliable by **diversifying**: many instance
types and AZs, with the **price-capacity-optimized** allocation strategy. An Auto Scaling group
with a **mixed instances policy** keeps an On-Demand base and adds Spot above it. Spot doesn't suit
databases or anything that can't be interrupted.

## Choosing the platform

- **Graviton** (Arm-based) instances usually give better price-performance than comparable x86
  instances, for EC2, RDS, Aurora, ElastiCache, OpenSearch, Lambda and Fargate; most interpreted
  and Java workloads move without code changes.
- **Burstable** instances (T family) suit low average CPU with occasional bursts; in unlimited mode,
  sustained high CPU costs extra.
- **Lambda** charges per request and per GB-second: ideal for spiky or mostly idle work, but a
  constantly busy function can cost more than a container or instance. Right-size its memory
  (Compute Optimizer or Lambda Power Tuning) and use Graviton.
- **Fargate** removes idle cluster capacity; **Fargate Spot** cuts interruptible tasks' cost
  further. Dense, steady container fleets can be cheaper on EC2 capacity providers.

```question
id: spot-batch-checkpoint
prompt: >-
  A nightly image-processing job runs for four hours on 50 instances. It processes files from an
  SQS queue, saves its progress to S3, and can finish any time before 7 a.m. What is the MOST
  cost-effective way to run it?
choices:
  - text: Spot Instances in an Auto Scaling group across several instance types and AZs, scaled on the queue's depth
    correct: true
  - text: On-Demand Instances with a 3-year Savings Plan
    why: A commitment for 24 hours a day pays for 20 idle hours of every day.
  - text: Dedicated Hosts
    why: The most expensive option, with no benefit here.
  - text: Reserved Instances for 50 instances
    why: Pays for capacity that runs only four hours a day.
explanation: >-
  The job tolerates interruptions (the queue and checkpoints resume work) and has a flexible
  deadline: diversified Spot capacity fits.
```

## Databases

| Situation | Cost-effective choice |
|---|---|
| Unpredictable or spiky relational load, idle periods | **Aurora Serverless v2** (scales in fine steps, down to zero when idle with automatic pause) |
| Steady relational load | Right-sized provisioned instances + **Database Savings Plans** or reserved instances |
| Aurora with heavy I/O (I/O over about 25% of the Aurora bill) | **Aurora I/O-Optimized**: no I/O charges, higher instance and storage price |
| Read-heavy load on a large database | **Read replicas** or a **cache** (ElastiCache, DAX) instead of a bigger primary |
| DynamoDB with unpredictable or new traffic | **On-demand** capacity mode |
| DynamoDB with steady, predictable traffic | **Provisioned** capacity with auto scaling, plus reserved capacity |
| DynamoDB table that is mostly storage, rarely read | **Standard-IA table class** |
| Development databases used during office hours | Stop them, or Aurora Serverless v2 with automatic pause |

Licensing matters too: moving from commercial engines (Oracle, SQL Server) to Aurora PostgreSQL or
MySQL removes license costs, and **License Manager** tracks bring-your-own licenses.

:::exam
"Steady 24/7 baseline" → Savings Plans or RIs. "Can be interrupted", "flexible start time",
"checkpoints" → Spot. "Unpredictable", "infrequent", "idle most of the time" → serverless (Lambda,
Aurora Serverless v2, DynamoDB on-demand). "Development environment only used in office hours"
→ schedule it.
:::

```card
id: c-commitments
front: Which commitment covers what?
back: Compute Savings Plans — EC2 anywhere plus Fargate and Lambda (up to 66%). EC2 Instance Savings Plans — one family in one Region (up to 72%). Database Savings Plans — most managed databases, across engines and Regions, 1 year (up to 35%). Reserved Instances — specific attributes; zonal EC2 RIs also reserve capacity; RDS, ElastiCache, OpenSearch, Redshift and DynamoDB have their own.
```

```card
id: c-cost-levers-order
front: In what order should you optimize compute costs?
back: Turn off what's unused, right-size, schedule non-production, scale with demand and pick the right platform (Graviton, serverless, Spot for interruptible work) — and only then commit to the remaining steady baseline with Savings Plans or Reserved Instances.
```

```reflect
prompt: >-
  An e-commerce site runs 20 m5.2xlarge instances all year at 15% average CPU, doubles its traffic
  in December, runs nightly reports on 10 more On-Demand instances for two hours, and has a
  development copy that runs 24/7. Put the cost levers in order and estimate which saves most.
answer: >-
  Right-size first: at 15% CPU the fleet can probably move to smaller (and Graviton) instances,
  roughly halving it. Schedule the development copy to office hours (about 70% less). Run the
  nightly reports on Spot (up to 90% less). Then cover the new, smaller steady baseline with a
  Compute Savings Plan, and let Auto Scaling add On-Demand capacity for December. Right-sizing and
  the commitment save the most because they apply to the largest, always-on spend.
```
