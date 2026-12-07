---
title: EC2 performance and placement
minutes: 20
objectives:
  - Choose cluster, spread or partition placement groups for latency or fault isolation
  - Use enhanced networking and the Elastic Fabric Adapter for high-throughput and HPC workloads
  - Right-size instances with AWS Compute Optimizer and CloudWatch metrics
key_points:
  - Cluster placement groups pack instances close together in one AZ for the lowest latency and highest throughput
  - Spread placement groups put each instance on distinct hardware, at most seven running instances per AZ per group
  - Partition placement groups separate groups of instances onto different racks, for large distributed systems such as Kafka, HDFS and Cassandra
  - The Elastic Network Adapter provides enhanced networking; the Elastic Fabric Adapter adds OS-bypass for tightly coupled HPC and ML training
  - AWS Compute Optimizer recommends instance types and sizes from actual utilization
pretest: [ec2-placement-hpc, ec2-spread]
---

By default EC2 places your instances to spread risk across hardware. **Placement groups** let
you tell it something different — "keep these close together" or "keep these apart".

## Placement groups

| Strategy | How instances are placed | Use when | Limits |
|---|---|---|---|
| **Cluster** | Close together inside **one AZ**, on a low-latency, high-bandwidth network segment | Tightly coupled HPC, low-latency trading, big data jobs with heavy node-to-node traffic | One AZ: an AZ failure takes everything down |
| **Spread** | Each instance on **distinct racks** with separate network and power | A small number of critical instances that must not fail together (primary/standby pairs, quorum nodes) | **7 running instances per AZ** per group; can span AZs |
| **Partition** | Instances divided into **partitions**, each on its own set of racks; instances see their partition number | Large distributed and replicated systems (HDFS, HBase, Cassandra, Kafka) that place replicas in different partitions | Up to 7 partitions per AZ, hundreds of instances in total |

```mermaid
flowchart LR
  subgraph cluster[Cluster: one AZ, close together]
    c1[i1] --- c2[i2] --- c3[i3]
  end
  subgraph spread[Spread: one instance per rack]
    s1[i1 rack A]
    s2[i2 rack B]
    s3[i3 rack C]
  end
  subgraph partition[Partition: groups on separate racks]
    p1[partition 1<br/>i1..i20]
    p2[partition 2<br/>i21..i40]
    p3[partition 3<br/>i41..i60]
  end
```

```question
id: ec2-placement-cassandra
prompt: >-
  A company runs a 90-node Apache Cassandra cluster on EC2. Replicas of each piece of data must
  be stored on hardware that does not share racks, and the database needs to know which nodes
  share hardware. Which placement strategy should be used?
choices:
  - text: A partition placement group
    correct: true
  - text: A cluster placement group
    why: It packs instances close together, increasing correlated failures.
  - text: A spread placement group
    why: It is limited to seven running instances per AZ.
  - text: No placement group, with instances spread by the default placement
    why: The default gives no rack-level guarantees or topology information.
explanation: Partition placement groups isolate groups of instances on separate racks and expose the partition number to the application.
```

## Network performance

- **Enhanced networking** with the **Elastic Network Adapter (ENA)** gives high bandwidth (up to
  hundreds of Gbps on the largest instances), higher packet rates and lower latency. It is on for
  all current-generation instances. Instance types with `n` add more bandwidth.
- The **Elastic Fabric Adapter (EFA)** adds **OS-bypass** for tightly coupled HPC (MPI) and
  distributed ML training (NCCL): applications talk to the network hardware directly, with lower
  and more consistent latency. Combine it with a cluster placement group.
- Bandwidth to EBS is separate from network bandwidth on **EBS-optimized** instances (the default
  on current generations).
- Traffic between instances in the same AZ over private IPs is free; across AZs it costs per GB
  in each direction — keep chatty components in the same AZ when the design allows it.

```card
id: c-ec2-efa
front: ENA vs EFA?
back: "ENA: enhanced networking for high bandwidth and packet rates, on all current instances. EFA: adds OS-bypass for tightly coupled HPC (MPI) and ML training, used with cluster placement groups."
```

## Right-sizing

Running instances that are too large is the most common EC2 waste. **AWS Compute Optimizer**
analyzes CloudWatch utilization (including memory, if the CloudWatch agent publishes it) and
recommends instance types and sizes — also for Auto Scaling groups, EBS volumes, Lambda functions,
ECS services on Fargate and RDS. Right-size **before** buying Savings Plans or RIs, or you commit
to the waste.

```question
id: ec2-rightsize-order
domain: cost
prompt: >-
  A company is about to buy a 3-year Savings Plan for its EC2 fleet. Many instances average 8% CPU
  utilization. What should it do FIRST?
choices:
  - text: Right-size the instances with AWS Compute Optimizer recommendations, then size the Savings Plan to the new usage
    correct: true
  - text: Buy the Savings Plan for the current usage, then right-size
    why: The commitment would then exceed what the right-sized fleet uses.
  - text: Move all instances to Spot
    why: Steady production workloads are not a Spot fit, and it does not fix oversizing.
  - text: Switch to Dedicated Hosts
    why: That increases cost and does not address utilization.
explanation: Right-size first so that the commitment matches what you will actually run.
```

```reflect
prompt: An HPC team asks for "the fastest possible network" for a 64-node simulation, and also wants it to survive an AZ outage. What do you tell them?
answer: >-
  The fastest option is a cluster placement group in one AZ with EFA-enabled instances, which
  gives the lowest latency for MPI traffic — but one AZ is a single failure domain. Resilience for
  such jobs usually comes from checkpointing to S3 or FSx and being able to restart the job in
  another AZ, not from spreading a tightly coupled cluster across AZs, which would hurt its
  performance.
```
