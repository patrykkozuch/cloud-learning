---
title: "Final review: traps, look-alikes and your last week"
minutes: 35
objectives:
  - Recognize the distractor patterns that make wrong answers look right
  - Tell apart services that often appear side by side in answer options
  - Check your readiness in each domain against a short list of essentials
  - Plan the last week before the exam and the exam itself
key_points:
  - Wrong answers are usually plausible — they work but add operations, use the right service with the wrong feature, describe a feature that doesn't exist, do far more than needed, or take a security shortcut
  - "Look-alike pairs decide many questions: SQS, SNS or EventBridge; Kinesis Data Streams or Firehose; gateway or interface endpoints; CloudFront or Global Accelerator; EFS or FSx; Secrets Manager or Parameter Store; GuardDuty, Inspector or Macie"
  - Guardrails don't grant — SCPs, RCPs and permissions boundaries only limit, and security groups can't deny
  - The standby of a Multi-AZ DB instance serves no reads; read replicas and the standbys of a Multi-AZ DB cluster do
  - Replication copies mistakes as fast as data; only backups, versions and point-in-time recovery take you back in time
  - In the last week, take the practice exam, study every wrong and every guessed answer, and work on the weakest domain rather than rereading the strongest
pretest: [rev-scp-no-grant, rev-standby-reads]
---

You met the format in the first module: 65 questions in 130 minutes, 720 of 1,000 to pass, and no
penalty for guessing. This lesson is about the questions you can almost answer — the ones where
two options look right. They are decided by recognizing how wrong answers are built, by knowing
the look-alike services apart, and by having no blind spot in any domain.

## Six kinds of wrong answer

The people who write exam questions make wrong answers plausible on purpose. Most fall into six
patterns:

| Pattern | What it looks like | Example |
|---|---|---|
| **Works, but more work** | A script, a cron job on an instance, a self-managed cluster — where a managed feature does the job | A Lambda function that copies new objects to another Region every hour, instead of S3 Replication |
| **Right service, wrong feature** | A real service, used for something it doesn't do | Reading from the standby of a Multi-AZ DB instance; S3 Transfer Acceleration to speed up downloads for millions of users (CloudFront does that) |
| **Doesn't exist** | A plausible-sounding feature | "Enable Multi-AZ on the EC2 instance"; "replicate the EBS volume to another Region" (you copy snapshots); "attach a security group to the bucket" |
| **Far too much** | A solution sized for a different problem | Direct Connect for a one-time 2 TB upload; a second Region when the requirement is to survive an AZ failure |
| **Security shortcut** | Makes it work by making it unsafe | Access keys in code or user data; `0.0.0.0/0`; the root user; turning encryption off; a public bucket to share one file |
| **Wrong layer** | A control that can't act where the problem is | A security group rule to deny an IP address (security groups only allow); AWS WAF against a network-layer flood (that's Shield); a NACL that forgets the ephemeral ports for return traffic |

Two habits beat these patterns. First, **test each option against every requirement**, and
strike it the moment it misses one. Second, when two options survive, let the **qualifier**
decide — MOST cost-effective, LEAST operational overhead, MINIMAL changes — and if it doesn't,
prefer the option with fewer moving parts.

```question
id: rev-block-attacking-ips
prompt: >-
  A public web application runs on EC2 instances behind an Application Load Balancer. The
  security team has identified 40 IP addresses that send malicious requests, and wants them
  blocked before they reach the application, without changing the application. What should a
  solutions architect do?
choices:
  - text: Create an AWS WAF web ACL with an IP set rule that blocks the addresses, and associate it with the load balancer
    correct: true
  - text: Add deny rules for the addresses to the load balancer's security group
    why: Security groups only have allow rules.
  - text: Rely on AWS Shield Standard to block the addresses
    why: Shield Standard protects against common network-layer DDoS attacks automatically; it doesn't block chosen addresses.
  - text: Turn on Amazon GuardDuty
    why: GuardDuty detects threats and reports findings; it doesn't block traffic.
explanation: >-
  AWS WAF filters HTTP requests at the load balancer, CloudFront or API Gateway, by IP sets,
  managed rule groups, rate limits and request content. A NACL deny rule on the load balancer's
  subnets would also work, but security groups can't deny.
```

```card
id: c-rev-distractors
front: What six patterns make wrong answers look right?
back: Works but adds work (scripts, cron, self-managed clusters); right service, wrong feature (reads from a Multi-AZ standby); a feature that doesn't exist (Multi-AZ for an EC2 instance); far too much (Direct Connect for a one-time upload); a security shortcut (keys in code, 0.0.0.0/0, public buckets); the wrong layer (security groups can't deny, WAF can't stop a network flood).
```

## Look-alikes

Many questions offer two services that sound interchangeable. One difference decides it:

| These… | …differ in |
|---|---|
| **SQS / SNS / EventBridge** | SQS is a queue that consumers pull from, one consumer per message; SNS pushes each message to every subscriber; EventBridge routes events from AWS services, SaaS partners and your applications to targets by their content, and adds schedules, archives and replay |
| **Kinesis Data Streams / Data Firehose** | Data Streams keeps records in order per shard for up to 365 days and lets you write the consumers; Firehose delivers to S3, Redshift, OpenSearch and partners with buffering and conversion, fully managed, with no replay |
| **Gateway / interface endpoint** | Gateway endpoints exist only for S3 and DynamoDB, work through route tables and are free; interface endpoints are network interfaces in your subnets for most services, charged per hour and per GB, and reachable from on-premises |
| **CloudFront / Global Accelerator** | CloudFront caches HTTP content at edge locations; Global Accelerator gives two static anycast IP addresses and carries TCP or UDP over the AWS network to the nearest healthy endpoint, without caching |
| **ALB / NLB** | ALB works at layer 7 — HTTP routing by host, path and header, AWS WAF, Lambda targets; NLB works at layer 4 — TCP, UDP and TLS, extreme throughput, a static IP address per AZ |
| **EFS / FSx** | EFS is elastic NFS for Linux across AZs; FSx for Windows File Server serves SMB with Active Directory; FSx for Lustre serves HPC and links to S3; FSx for NetApp ONTAP serves NFS, SMB and iSCSI with ONTAP features; FSx for OpenZFS serves NFS with ZFS features |
| **EBS / instance store** | EBS is network storage that survives a stop and has snapshots; instance store is physically attached, fastest, and lost when the instance stops or its host fails |
| **Secrets Manager / Parameter Store** | Secrets Manager rotates secrets automatically, replicates them to other Regions and charges per secret; Parameter Store holds configuration and SecureString values without built-in rotation, with free standard parameters |
| **GuardDuty / Inspector / Macie / Detective** | GuardDuty detects threats in account, network and DNS activity; Inspector finds vulnerabilities in instances, container images and functions; Macie finds sensitive data in S3; Detective helps investigate a finding |
| **Security Hub / Config** | Security Hub gathers findings and checks security standards across accounts; Config records resource configurations over time and evaluates rules |
| **Multi-AZ DB instance / Multi-AZ DB cluster / read replica** | A Multi-AZ DB instance has one synchronous standby that serves no reads; a Multi-AZ DB cluster has two readable standbys; a read replica is asynchronous, can be in another Region, and can be promoted |
| **Aurora Global Database / RDS cross-Region read replica** | Aurora replicates at the storage layer, typically in under a second, with managed switchover and failover; an RDS cross-Region replica uses the engine's asynchronous replication and is promoted by hand |
| **Compute Savings Plans / EC2 Instance Savings Plans and RIs / Spot** | Compute Savings Plans apply across instance families, Regions, Fargate and Lambda; Instance Savings Plans and RIs give a bigger discount for less flexibility; Spot gives the biggest discount but can be interrupted |

:::exam
Watch the words **"replication"** and **"backup"**. Replication — S3 Replication, DynamoDB global
tables, Aurora replicas — copies a mistaken delete or a corrupting write in seconds. When a
question is about recovering from a bad deployment or ransomware, the answer is versions,
point-in-time recovery or backups, ideally in another account under a vault lock.
:::

```question
id: rev-recover-replicated-deletes
domain: resilient
prompt: >-
  A company runs a DynamoDB global table in two Regions to survive a Regional outage. A faulty
  release deleted 5,000 items at 14:02, and the deletes reached both Regions within seconds. What
  should the company have turned on to recover the items with the least effort?
choices:
  - text: Point-in-time recovery, to restore the table as it was at 14:01 into a new table and copy the items back
    correct: true
  - text: A replica in a third Region
    why: It would have received the deletes too.
  - text: DynamoDB Accelerator (DAX)
    why: A read cache, not a backup.
  - text: Auto scaling of the table's write capacity
    why: Capacity has nothing to do with recovering data.
explanation: >-
  Global tables protect against the loss of a Region, not against bad writes. Point-in-time
  recovery restores any second of the last 35 days (or a shorter recovery period you choose) into
  a new table.
```

## Domain checklists

Before you book, make sure you can do everything on these lists without looking it up. Each item
points back to a module of this course.

**Design secure architectures (30%)**

- Evaluate a request against IAM policies, resource policies, SCPs, RCPs and permissions
  boundaries — and know that an explicit deny always wins.
- Choose between IAM roles, IAM Identity Center, Cognito user pools and identity pools.
- Layer network controls: private subnets, security group references, NACLs, endpoints, AWS WAF,
  Shield and Network Firewall.
- Encrypt at rest with KMS (key policies, grants, multi-Region keys) and in transit with TLS and
  ACM; keep secrets in Secrets Manager.
- Protect S3 with Block Public Access, policy conditions, Object Lock, presigned URLs and origin
  access control.
- Detect and respond with CloudTrail, Config, GuardDuty, Security Hub, Macie, Inspector and
  EventBridge.

**Design resilient architectures (26%)**

- Spread every tier across AZs: load balancers, Auto Scaling with ELB health checks, a NAT gateway
  per AZ, Multi-AZ databases.
- Decouple with SQS, SNS, EventBridge and Step Functions; add dead-letter queues and make
  consumers idempotent.
- Choose a disaster recovery strategy from the RTO and RPO: backup and restore, pilot light, warm
  standby or multi-site active/active.
- Use Route 53 health checks with failover, latency, weighted and geolocation routing.
- Back up with AWS Backup across accounts and Regions under a vault lock, and test the restores.

**Design high-performing architectures (24%)**

- Choose compute: instance families, Auto Scaling policies and metrics, containers on ECS, EKS or
  Fargate, and Lambda.
- Choose storage: EBS volume types, instance store, EFS and FSx, and S3 performance features.
- Choose databases: RDS and Aurora, DynamoDB capacity modes and indexes, ElastiCache and DAX, and
  purpose-built engines.
- Use the edge: CloudFront and Global Accelerator.
- Ingest and transform data with Kinesis, Firehose, MSK, Glue, Athena and EMR.

**Design cost-optimized architectures (20%)**

- See and control spending with Cost Explorer, Budgets, Cost Anomaly Detection and cost
  allocation tags.
- Match pricing models to load: On-Demand, Savings Plans, Reserved Instances, Spot and
  serverless.
- Match storage classes to access patterns, with lifecycle rules or Intelligent-Tiering.
- Cut data transfer with gateway endpoints, CloudFront and fewer NAT and cross-AZ bytes.
- Right-size databases with Aurora Serverless v2, the right DynamoDB capacity mode and
  commitments for steady load.

```card
id: c-rev-guardrails
front: Which policies grant permissions, and which only limit them?
back: Identity-based policies and resource-based policies grant. SCPs limit what identities in member accounts can do, RCPs limit what can be done to resources in member accounts, and permissions boundaries limit one user or role — none of them grants anything. An explicit deny anywhere wins. Security groups only allow; NACLs allow and deny.
```

## Your last week

- **Seven days out:** take the practice exam under exam conditions — 130 minutes, no notes —
  and write down your score in each domain.
- **Days six to three:** for every wrong *and every guessed* answer, write one sentence on why
  the right answer wins and one on why yours lost. Revisit the modules of your weakest domain and
  redo their labs. Keep your flashcard reviews going.
- **Days two and one:** reread the keyword decoder and the look-alikes, and take the practice
  exam again. Aim for a comfortable margin — around 80% — because the real questions will be new
  to you. Stop early the evening before.
- **In the exam:** read the last sentence of each question first, so you know what is asked and
  which qualifier applies; then read the scenario for its requirements. Strike options that miss
  a requirement. If a question takes more than about two minutes, choose your best guess, flag it
  and move on. Answer every question.

```reflect
prompt: >-
  Look back at your practice exam results or at the questions you found hardest in this course.
  Which domain or look-alike pair costs you the most points, and what exactly will you do about it
  this week?
answer: >-
  A good plan names a specific gap and a specific action. For example — "I mix up gateway and
  interface endpoints and pick NAT gateways too often; I will reread the endpoints lesson, redo the
  private endpoints lab, and explain to myself for each wrong question which requirement the right
  answer met that mine missed." Vague plans such as "review networking" rarely change the score.
```
