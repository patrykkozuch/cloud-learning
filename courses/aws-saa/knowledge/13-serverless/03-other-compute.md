---
title: Batch, platforms and compute at the edge
minutes: 20
objectives:
  - Run batch and HPC jobs with AWS Batch
  - Choose Elastic Beanstalk or Lightsail for simple application hosting
  - Extend AWS to on-premises sites and the edge with Outposts, Local Zones and Wavelength
  - Pick a compute service from a scenario's requirements
key_points:
  - AWS Batch queues containerized jobs and provisions EC2, Spot or Fargate capacity for them
  - Elastic Beanstalk deploys web applications onto managed EC2, load balancing and scaling — you keep control of the resources
  - Lightsail bundles simple servers, databases and networking at a fixed monthly price
  - Outposts runs AWS infrastructure in your data center; Local Zones bring AWS closer to metro areas; Wavelength sits in 5G networks
  - Amazon EVS runs VMware Cloud Foundation in your VPC for VMware migrations
pretest: [batch-jobs, outposts-local]
---

## AWS Batch

**AWS Batch** runs large numbers of batch jobs — rendering, simulations, genomics, financial risk
models. You submit containerized jobs to **job queues**; Batch places them on **compute
environments** that it scales from zero: EC2 (On-Demand or **Spot**), Fargate, or EKS clusters.
It handles dependencies between jobs, retries, priorities and **array jobs** (thousands of
copies of one job over different inputs). For tightly coupled HPC, **AWS ParallelCluster** builds
Slurm clusters with EFA networking and FSx for Lustre.

Batch vs Lambda: Batch fits jobs that run for minutes to days, need lots of CPU, GPUs or memory,
or must be queued. Lambda fits short, event-driven work.

## Application platforms

- **AWS Elastic Beanstalk** takes your code (Java, .NET, Node.js, Python, PHP, Ruby, Go or Docker)
  and provisions EC2, Auto Scaling, a load balancer, monitoring and rolling deployments. You can
  still see and tune the resources. Good for teams that want a quick path to a standard web
  application.
- **Amazon Lightsail** offers virtual servers, managed databases, load balancers and containers
  for a predictable monthly price — for simple websites, blogs and small business applications.

## Beyond the Region

| Service | What it is | Use it for |
|---|---|---|
| **AWS Outposts** | AWS-managed racks or servers in your own data center, running EC2, EBS, ECS, EKS, RDS and more | Low latency to on-premises systems, local data processing, data residency |
| **AWS Local Zones** | AWS infrastructure in metropolitan areas, attached to a parent Region | Single-digit millisecond latency for users in that city — media production, gaming, real-time apps |
| **AWS Wavelength** | AWS compute inside telecom providers' 5G networks | Ultra-low latency for mobile devices — connected vehicles, AR/VR, live video |
| **Amazon EVS** | VMware Cloud Foundation running on EC2 bare-metal instances in your VPC | Moving VMware workloads to AWS without re-platforming |

:::exam
"Data must stay on premises but they want AWS APIs and services" → **Outposts**. "Low latency
for users in a specific city" → **Local Zones**. "Mobile 5G, ultra-low latency" →
**Wavelength**. "Thousands of containerized batch jobs, cheapest" → **AWS Batch with Spot**. "Deploy
a web app quickly without managing infrastructure details, but keep control" → **Elastic
Beanstalk**.
:::

## Choosing compute

| Scenario | Fits |
|---|---|
| Event-driven, short, spiky | Lambda |
| Containers without servers | ECS or EKS on Fargate |
| Kubernetes | EKS |
| Full control of the OS, special hardware, licenses | EC2 |
| Queued batch jobs | AWS Batch |
| Simple web app with managed infrastructure | Elastic Beanstalk, ECS Express Mode |
| Small fixed-price server | Lightsail |
| On premises, metro edge, 5G | Outposts, Local Zones, Wavelength |

```card
id: c-edge-compute
front: Outposts, Local Zones or Wavelength?
back: Outposts — AWS hardware in your own data center. Local Zones — AWS infrastructure in a metro area near users. Wavelength — AWS compute inside 5G carrier networks for mobile devices.
```

```question
id: batch-genomics
domain: cost
prompt: >-
  A research lab runs 10,000 independent genome analyses each month. Each takes 1 to 4 hours on a
  large instance, results can be delayed, and failed jobs can simply be retried. What is the MOST
  cost-effective approach?
choices:
  - text: AWS Batch array jobs on a compute environment that uses Spot Instances
    correct: true
  - text: Lambda functions invoked in parallel
    why: Jobs longer than 15 minutes do not fit Lambda.
  - text: A fleet of On-Demand EC2 instances kept running all month
    why: Pays for idle time between runs and full On-Demand prices.
  - text: An Elastic Beanstalk worker environment with On-Demand instances
    why: More management and higher prices than Batch with Spot.
explanation: Batch queues and scales the jobs, and Spot capacity cuts costs for retryable work.
```

```question
id: local-zone-latency
prompt: >-
  A film studio in Los Angeles needs single-digit millisecond latency between artists' workstations
  and rendering servers running on AWS. The nearest Region is too far away. What should it use?
choices:
  - text: An AWS Local Zone in Los Angeles
    correct: true
  - text: AWS Wavelength
    why: Designed for 5G mobile devices.
  - text: CloudFront
    why: Caches content; it does not run rendering servers.
  - text: Global Accelerator
    why: Improves network paths to a Region but cannot remove the distance.
explanation: Local Zones place AWS compute and storage in specific metro areas, close to users.
```

```reflect
prompt: A manufacturer must process machine data on the factory floor within a few milliseconds, and regulations keep that data on site — but the team wants the same tools and APIs it uses in AWS. What would you propose, and what remains the company's responsibility?
answer: >-
  AWS Outposts in the factory's data center: EC2, EBS, ECS or EKS and local data stores, managed
  through the same APIs and consoles and connected to the parent Region. AWS delivers, monitors,
  patches and replaces the hardware. The company provides the space, power, cooling, physical
  security and a reliable network link to the Region, and keeps responsibility for its workloads
  and data as usual.
```
