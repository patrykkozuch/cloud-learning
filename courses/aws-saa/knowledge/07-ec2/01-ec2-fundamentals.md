---
title: EC2 fundamentals
minutes: 25
objectives:
  - Read an instance type name and pick a family for compute-, memory-, storage- or accelerator-heavy workloads
  - Explain burstable instances, Graviton processors and when each saves money
  - Build instances repeatably from AMIs, launch templates and user data
  - Know what happens to an instance and its data on stop, hibernate and terminate
key_points:
  - "Instance types read family, generation, processor and options, then size — m7g.xlarge is general purpose, 7th generation, Graviton, extra large"
  - C is compute-optimized, R and X memory-optimized, I and D storage-optimized, P, G, Inf and Trn accelerated; M and T are general purpose
  - Burstable T instances earn CPU credits while idle and spend them in bursts; they suit spiky, mostly idle workloads
  - Graviton (Arm) instances usually give the best price-performance for software that runs on Arm
  - AMIs are Regional; copy them to other Regions, and build golden images with EC2 Image Builder
  - Stopping keeps EBS volumes but loses instance store data; hibernation also keeps memory on the encrypted root volume
pretest: [ec2-family-memory, ec2-burstable]
---

**Amazon EC2** gives you virtual servers — *instances* — in minutes, billed per second for
Linux. The exam rarely asks how to click one together; it asks which type, which purchasing
option, and which placement fit a scenario.

## Reading an instance type

`m7g.xlarge` reads as:

| Part | Meaning |
|---|---|
| `m` | **Family**: general purpose |
| `7` | **Generation**: newer generations give more performance per dollar |
| `g` | **Processor and options**: `g` Graviton (Arm), `i` Intel, `a` AMD; `d` local NVMe instance store, `n` more network bandwidth, `e` extra memory or storage |
| `xlarge` | **Size**: each step up (`large`, `xlarge`, `2xlarge`…) doubles vCPUs and memory, and the price |

| Family | Optimized for | Typical workloads |
|---|---|---|
| **M**, **T** | General purpose (balanced) | Web and application servers, small databases, development |
| **C** | Compute | Batch processing, media encoding, gaming servers, scientific modeling, high-performance web servers |
| **R**, **X**, **z** | Memory | In-memory databases and caches, real-time big data analytics, SAP HANA |
| **I**, **D**, **H** | Storage (fast local disks) | NoSQL databases, data warehousing, Kafka, distributed file systems |
| **P**, **G**, **Inf**, **Trn**, **F** | Accelerated computing | ML training (P, Trn) and inference (Inf, G), graphics, FPGA workloads |

```question
id: ec2-family-batch
prompt: >-
  A company runs a CPU-bound video transcoding application that needs many cores but only modest
  memory. Which instance family is the MOST cost-effective fit?
choices:
  - text: Compute optimized (C family)
    correct: true
  - text: Memory optimized (R family)
    why: It pays for memory that the application does not need.
  - text: Storage optimized (I family)
    why: It is built for local disk I/O, not raw CPU.
  - text: Burstable general purpose (T family)
    why: A constantly busy CPU would exhaust its credits.
explanation: C instances have the highest ratio of compute to memory and price.
```

## Burstable instances and Graviton

**T instances** (`t3`, `t4g`…) provide a baseline CPU level and earn **CPU credits** while they
run below it; they spend credits to burst above it. In **unlimited** mode (the default for T3 and
T4g) they can keep bursting and you pay for the surplus. They are cheap for spiky, mostly idle
workloads — development servers, small web sites — and expensive or slow for constant load.

**AWS Graviton** processors (instance types with `g`, such as `m7g`, `c7g`, `r8g`) are Arm-based
and typically give the best price-performance on EC2, and also power managed services such as
RDS, ElastiCache, Lambda and Fargate. Code must run on Arm: interpreted languages and most open
source software do; some commercial or compiled software does not.

## AMIs, launch templates and user data

An **Amazon Machine Image (AMI)** is the template for an instance's root volume: operating system,
configuration and installed software. AMIs are **Regional** — to launch in another Region, copy
the AMI there — and can be shared with other accounts or your organization. An AMI backed by EBS
snapshots inherits their encryption.

Two ways to configure instances, often combined:

- **Golden AMI**: bake software and hardening into the image (with **EC2 Image Builder** as a
  pipeline). Instances start fast and identical.
- **User data**: a script that runs at first boot to install or configure things. Flexible, but
  every launch takes longer and depends on external repositories.

A **launch template** stores everything for a launch — AMI, instance type, security groups, IAM
instance profile, user data, metadata options (IMDSv2), storage — with versions. Auto Scaling
groups, EC2 Fleet and Spot use it.

:::tip
For fleets that scale out quickly, move slow installation steps from user data into the AMI.
Long bootstraps are a common reason why scaling reacts too slowly to a spike.
:::

## Instance lifecycle

| Action | Compute billing | EBS volumes | Instance store | Memory | Public IPv4 |
|---|---|---|---|---|---|
| **Stop** | Stops | Kept (still billed) | **Lost** | Lost | Released (Elastic IPs stay) |
| **Hibernate** | Stops | Kept | Lost | **Saved to the encrypted root volume**, restored on start | Released |
| **Terminate** | Stops | Root deleted by default; others kept unless set to delete | Lost | Lost | Released |
| **Reboot** | Continues | Kept | Kept | Lost | Kept |

**Hibernation** suits applications with long warm-up (large caches loaded into memory): they
resume where they were instead of starting cold. It needs an encrypted EBS root volume large
enough for the RAM, and is supported on many but not all instance types.

If the underlying host fails, EC2 **automatic recovery** (on by default for supported instance
types) moves the instance to new hardware with the same ID, private IPs and EBS volumes. For
real resilience, though, run several instances in several AZs behind a load balancer.

```card
id: c-ec2-type-name
front: Decode m7gd.2xlarge.
back: "General purpose (m), 7th generation, Graviton processor (g), local NVMe instance store (d), size 2xlarge (8 vCPUs, 32 GiB)."
```

```question
id: ec2-hibernate
prompt: >-
  An application on EC2 loads a 40 GB in-memory cache at startup, which takes 20 minutes. The
  instance is stopped every night to save money, and the morning warm-up delays users. What is
  the simplest way to reduce the warm-up time?
choices:
  - text: Enable hibernation and hibernate the instance at night instead of stopping it
    correct: true
  - text: Store the cache on an instance store volume
    why: Instance store data is lost when the instance stops.
  - text: Use a larger instance type so that the cache loads faster
    why: It costs more and still loads the cache from scratch.
  - text: Take an AMI of the running instance every night
    why: AMIs capture disks, not memory.
explanation: Hibernation saves RAM to the encrypted root volume and restores it on start, so the cache is warm immediately.
```

```reflect
prompt: Your team installs 30 packages from the internet in user data every time an instance launches. Scale-outs take 12 minutes. What would you change, and what new process would that require?
answer: >-
  Bake the packages into a golden AMI (for example with an EC2 Image Builder pipeline) and keep
  only environment-specific configuration in user data, so instances are ready in a minute or two
  and do not depend on external repositories during a spike. The trade-off is an image pipeline:
  rebuild and test AMIs regularly for patches, and roll them out with launch template versions and
  instance refresh.
```
