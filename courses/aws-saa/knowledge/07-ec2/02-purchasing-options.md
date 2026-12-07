---
title: EC2 purchasing options
minutes: 25
domain: cost
objectives:
  - Match On-Demand, Savings Plans, Reserved Instances, Spot and Dedicated options to workload patterns
  - Explain the trade-offs between Compute Savings Plans, EC2 Instance Savings Plans and Reserved Instances
  - Design Spot usage that survives interruptions
  - Reserve capacity with On-Demand Capacity Reservations and combine them with discounts
key_points:
  - On-Demand has no commitment; use it for short, spiky or unpredictable workloads and as the baseline to compare against
  - Savings Plans trade a 1- or 3-year hourly spend commitment for up to 72% off; Compute Savings Plans also cover Fargate and Lambda and any Region or family
  - Standard Reserved Instances give the largest discounts for a fixed instance family and Region; only zonal RIs and Capacity Reservations guarantee capacity
  - Spot uses spare capacity for up to 90% off, with a two-minute interruption notice — only for fault-tolerant, flexible workloads
  - Dedicated Hosts give you a physical server with visible sockets and cores for bring-your-own-license software
  - On-Demand Capacity Reservations guarantee capacity in an AZ without a discount; Savings Plans or regional RIs add the discount
pretest: [ec2-spot-batch, ec2-sp-flexibility]
labs: [spot-capacity]
---

The same instance can cost very different amounts depending on how you buy it. Cost questions on
the exam usually hinge on three facts about the workload: **how long** it runs, **how steady** it
is, and **whether it can be interrupted**.

## The options

| Option | Commitment | Discount vs On-Demand | Best for |
|---|---|---|---|
| **On-Demand** | None, per second | — | Short, spiky or unpredictable workloads; first months of a new app |
| **Compute Savings Plans** | $/hour for 1 or 3 years | Up to 66% | Steady spend that may change instance family, size, OS, Region — also **Fargate and Lambda** |
| **EC2 Instance Savings Plans** | $/hour for one instance **family in one Region**, 1 or 3 years | Up to 72% | Steady use of one family (any size, OS, AZ) |
| **Standard Reserved Instances** | Instance attributes for 1 or 3 years | Up to 72% | Very predictable usage; can be sold on the RI Marketplace |
| **Convertible Reserved Instances** | Same, exchangeable for other attributes | Less than Standard | Predictable usage that may change family |
| **Spot Instances** | None, can be interrupted | Up to 90% | Fault-tolerant, flexible work: batch, CI, rendering, big data, stateless web behind load balancers |
| **Dedicated Hosts** | On-Demand or reserved | — | Licenses tied to sockets or cores, compliance needing a dedicated physical server |
| **Dedicated Instances** | On-Demand or reserved | — | Hardware not shared with other AWS accounts, without host-level control |

All upfront, partial upfront and no upfront payment options exist for Savings Plans and RIs;
more upfront and longer terms give larger discounts.

:::exam
Savings Plans are the default modern answer for "steady usage, reduce cost, keep flexibility".
**Compute** Savings Plans if instances may change family or Region, or containers move to
Fargate; **EC2 Instance** Savings Plans for the biggest discount on one family. A Reserved
Instance question usually adds a detail such as "guarantee capacity in a specific AZ" (zonal RI)
or "sell unused reservations" (Standard RI Marketplace).
:::

```question
id: ec2-sp-mixed
prompt: >-
  A company runs a steady baseline of EC2 instances 24/7, plans to move part of the workload to
  AWS Fargate next year, and may switch instance families. It wants the largest discount that
  covers all of this. Which option should it buy?
choices:
  - text: A 3-year Compute Savings Plan
    correct: true
  - text: 3-year Standard Reserved Instances for the current instance types
    why: They do not apply to Fargate or other families.
  - text: A 3-year EC2 Instance Savings Plan
    why: It is limited to one instance family in one Region and does not cover Fargate.
  - text: Spot Instances for the baseline
    why: A steady 24/7 baseline should not depend on interruptible capacity.
explanation: Compute Savings Plans apply across instance families, Regions, Fargate and Lambda.
```

## Spot Instances

**Spot Instances** run on spare EC2 capacity at steep discounts. When EC2 needs the capacity
back, it gives a **two-minute interruption notice** (in instance metadata and as an EventBridge
event) and then stops, hibernates or terminates the instance. An earlier **rebalance
recommendation** signals elevated risk.

Spot works when the workload is **flexible**:

- **Diversify**: allow many instance types and sizes across all AZs. The
  **price-capacity-optimized** allocation strategy picks the pools least likely to be interrupted
  at a low price.
- Make work **interruptible**: checkpoint long jobs, keep state outside the instance (S3,
  DynamoDB, SQS), and handle the two-minute notice.
- **Mix** with On-Demand: an Auto Scaling group with a mixed instances policy can keep an
  On-Demand base (say two instances) and fill the rest with Spot; **capacity rebalancing**
  replaces Spot instances proactively when a rebalance recommendation arrives.

Spot is wrong for anything that cannot be interrupted: a single database server, a stateful
license server, or a job that must finish by a deadline without checkpoints.

```question
id: ec2-spot-stateful
prompt: >-
  Which workload is the WORST fit for Spot Instances?
choices:
  - text: A single EC2 instance that runs the company's only production database
    correct: true
  - text: Nightly image rendering that checkpoints progress to S3
    why: Checkpointed batch work is a classic Spot use.
  - text: Stateless web servers in an Auto Scaling group behind a load balancer, with an On-Demand base
    why: Interrupted instances are replaced and traffic shifts to healthy ones.
  - text: CI build agents that retry failed jobs
    why: Retriable, short jobs suit Spot.
explanation: An interruption would take down the only database; Spot is for fault-tolerant, flexible work.
```

## Reserving capacity

Discounts and capacity are separate things:

- **On-Demand Capacity Reservations** reserve capacity for a specific instance type in a specific
  AZ, for any duration, billed whether you use it or not. They give **no discount** on their own —
  combine them with **Savings Plans** or **regional Reserved Instances** to get one.
- **Zonal Reserved Instances** include a capacity reservation in their AZ; regional RIs and
  Savings Plans do not.
- **EC2 Capacity Blocks for ML** reserve GPU instances for a future window, for training runs.

Use them for events where capacity must be there — a launch, a migration cutover, disaster
recovery in another Region.

```card
id: c-ec2-capacity-vs-discount
front: Which EC2 options guarantee capacity, and which only give a discount?
back: "Capacity: On-Demand Capacity Reservations and zonal Reserved Instances. Discount only: Savings Plans and regional RIs (which can apply to Capacity Reservations)."
```

```reflect
prompt: A workload uses 20 instances around the clock, rises to 60 during business hours, and runs 200 instances of batch jobs at night that can be retried. How would you buy this capacity?
answer: >-
  Cover the steady 20 with a Savings Plan (Compute for flexibility, EC2 Instance for the largest
  discount). Run the daytime peak above that On-Demand, scaled by an Auto Scaling group — or add
  some Spot with an On-Demand base if the tier is stateless. Run the retriable night batch on Spot,
  diversified across instance types and AZs with price-capacity-optimized allocation. Review
  Savings Plan coverage and utilization regularly as the baseline changes.
```
