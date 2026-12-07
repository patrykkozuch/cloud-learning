---
title: Global infrastructure and shared responsibility
minutes: 20
objectives:
  - Describe Regions, Availability Zones, Local Zones, Wavelength Zones, Outposts and edge locations
  - Choose a Region from compliance, latency, service availability and price
  - Tell global, regional and zonal services apart, and what that means for availability
  - Split security duties between AWS and the customer for EC2, RDS and Lambda
key_points:
  - A Region is a separate geographic area with at least three Availability Zones; data stays in the Region unless you move it
  - An Availability Zone is one or more data centres with independent power, cooling and networking; spreading across AZs protects against a data-centre failure
  - AZ names (us-east-1a) are shuffled per account; AZ IDs (use1-az1) are the same everywhere
  - Choose a Region by compliance first, then latency to users, then service availability, then price
  - Local Zones, Wavelength Zones and Outposts bring AWS closer to users or on-premises systems when latency or data residency demands it
  - "Shared responsibility: AWS secures the cloud itself; you secure what you put in it — data, identities, configuration, and the guest OS on EC2"
  - The managed-service line moves up the stack — on RDS AWS patches the OS and engine, on Lambda AWS runs the whole runtime
pretest: [fnd-az-definition, fnd-shared-rds]
---

Most SAA questions are about **placement**: where a resource runs decides how it fails, how far
it is from its users, which laws apply to its data and what it costs. Start with the map.

## Regions

A **Region** is a geographic area (`eu-central-1` is Frankfurt, `us-east-1` is Northern
Virginia) that is isolated from every other Region. Services in one Region keep running when
another Region has a problem, and **your data does not leave a Region unless you copy or move
it** — which is what makes Regions the unit of data residency.

Pick a Region in this order:

1. **Compliance and data residency.** If the law says customer data stays in the EU, every
   non-EU Region is out, however fast or cheap it is.
2. **Latency.** Put workloads close to their users (or to the systems they talk to).
3. **Service and feature availability.** New services and instance types do not launch in every
   Region on day one.
4. **Price.** The same instance can cost noticeably different amounts in different Regions.

## Availability Zones

Each Region has **at least three Availability Zones (AZs)**. An AZ is one or more discrete data
centres with redundant power, cooling and networking. AZs in a Region are physically separated by
a meaningful distance (many kilometres, but within about 100 km of each other), so a fire, flood
or power cut takes out at most one, and they are linked by high-bandwidth, low-latency private
fibre — fast enough for **synchronous replication** between them.

```mermaid
flowchart TB
  subgraph region["Region eu-central-1"]
    subgraph az1["AZ euc1-az1"]
      dc1[(Data centre)]
      dc2[(Data centre)]
    end
    subgraph az2["AZ euc1-az2"]
      dc3[(Data centre)]
    end
    subgraph az3["AZ euc1-az3"]
      dc4[(Data centre)]
    end
    az1 <-- "low-latency links" --> az2
    az2 <--> az3
    az1 <--> az3
  end
```

:::note AZ names versus AZ IDs
AWS maps AZ **names** to physical AZs differently for each account, so your `us-east-1a` may be
another account's `us-east-1c`. That spreads load evenly. When you coordinate across accounts —
sharing subnets, or placing a client next to a vendor's endpoint — use the **AZ ID** (`use1-az1`),
which means the same physical zone everywhere.
:::

High availability on AWS starts with **using more than one AZ**. A single EC2 instance, a single
NAT gateway or a database without a standby is a *single point of failure*, however reliable the
hardware is.

```question
id: fnd-az-multi
prompt: An application runs on two EC2 instances in the same Availability Zone behind a load balancer. What is the main availability risk?
choices:
  - text: A failure of that Availability Zone stops the whole application
    correct: true
  - text: The load balancer cannot send traffic to two instances
    why: Load balancers spread traffic across many targets; the problem is where the targets live.
  - text: Instances in the same AZ cannot talk to each other
    why: They can; in fact traffic within an AZ is the fastest and cheapest.
  - text: A Region can only run one AZ's worth of instances per application
    why: There is no such limit.
explanation: Two instances protect against an instance failure, not an AZ failure. Spread them across at least two AZs.
```

## Closer to users: edge, Local Zones, Wavelength and Outposts

| Location | What it is | Typical reason to use it |
|---|---|---|
| **Edge locations** (points of presence) | Hundreds of sites in cities worldwide, plus larger regional edge caches | CloudFront caching, Route 53 DNS, Global Accelerator entry points, Shield and WAF at the edge |
| **Local Zones** | An extension of a Region in a large metro area, running a subset of services (EC2, EBS, some databases) | Single-digit-millisecond latency for users in that city (media rendering, gaming, real-time trading) |
| **Wavelength Zones** | AWS compute inside a telecom provider's 5G network | Ultra-low latency for mobile devices (connected vehicles, AR/VR, live video) |
| **AWS Outposts** | AWS-managed racks or servers in *your* data centre | Low latency to on-premises systems, local data processing, data that must stay on site |

:::exam Exam tip
*"Run AWS services on premises with the same APIs"* means **Outposts**. *"Single-digit
millisecond latency for users in a specific city"* points to **Local Zones**, and *"5G mobile
devices"* to **Wavelength**. *"Cache content close to users worldwide"* is **CloudFront**.
:::

## Global, regional and zonal services

Where a service lives decides what you must do to make it highly available:

| Scope | Examples | What it means for you |
|---|---|---|
| **Global** | IAM, Route 53, CloudFront, AWS Organizations | No Region to choose; AWS runs it everywhere |
| **Regional** | S3, DynamoDB, SQS, SNS, Lambda, EFS (Regional), VPC | AWS spreads it across AZs for you |
| **Zonal** | EC2 instances, EBS volumes, subnets, a NAT gateway, an RDS DB instance | You spread copies across AZs yourself |

A VPC spans every AZ in its Region, but each **subnet** lives in exactly one AZ. An **EBS volume**
can only be attached to instances in its own AZ; to move it, take a snapshot (snapshots are stored
regionally) and create a new volume elsewhere.

```card
id: c-fnd-zonal
front: Name three zonal resources you must spread across AZs yourself.
back: "EC2 instances, EBS volumes, subnets (also NAT gateways in zonal mode and single-AZ RDS instances)."
```

## The shared responsibility model

Security on AWS is split:

- **AWS is responsible for security *of* the cloud**: the facilities, hardware, network, the
  virtualisation layer and the software that runs managed services.
- **You are responsible for security *in* the cloud**: your data, who can access it (IAM), how
  you configure services (security groups, bucket policies, encryption settings), and anything you
  install and run yourself.

The line moves with the kind of service:

| | EC2 (infrastructure) | RDS (managed) | Lambda (serverless) |
|---|---|---|---|
| Physical security, hardware, network | AWS | AWS | AWS |
| Hypervisor / host OS | AWS | AWS | AWS |
| Guest OS patches | **You** | AWS | AWS |
| Database engine patches | **You** (if you install one) | AWS (in your maintenance window) | — |
| Runtime and scaling | **You** | Shared: you pick the instance size | AWS |
| Network rules (security groups, NACLs) | **You** | **You** | **You** (if it runs in a VPC) |
| IAM permissions, data, encryption choices | **You** | **You** | **You** |

Some controls are **shared**: AWS patches its infrastructure and you patch your guest OS and
applications; AWS trains its staff and you train yours. Others are **inherited**: you get AWS's
physical and environmental controls without doing anything.

**AWS Artifact** gives you AWS's own compliance reports (SOC, PCI DSS, ISO certifications) and
lets you accept agreements such as a HIPAA Business Associate Addendum — evidence for your
auditors that AWS's half of the model is in place.

```question
id: fnd-shared-lambda
prompt: A team moves an API from EC2 to AWS Lambda. Which task does the team still own?
choices:
  - text: Granting the function only the IAM permissions it needs
    correct: true
  - text: Patching the operating system the function runs on
    why: Lambda manages the OS and runtime patches.
  - text: Adding servers when traffic grows
    why: Lambda scales the execution environments for you, up to your concurrency limits.
  - text: Replacing failed hardware in the Availability Zone
    why: Hardware is always AWS's job.
explanation: Even in serverless, identity and access management, your code and your data stay on your side of the line.
```

```reflect
prompt: Why does moving from EC2 to a managed service such as RDS shrink, but never remove, your share of the security work?
answer: AWS takes over the layers it now operates — the guest OS and the database engine — but you still decide who can connect (security groups, database users, IAM), whether data is encrypted, how backups are retained and what the application does with the data. Configuration and data are always the customer's.
```
