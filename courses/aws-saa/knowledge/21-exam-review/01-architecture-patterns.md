---
title: Reference architectures and the keyword decoder
minutes: 40
objectives:
  - Review an architecture pillar by pillar and name its weakest points
  - Recognize six reference architectures and what each exam domain adds to them
  - Map requirement phrases in a question to the services and features they point to
key_points:
  - "Review a design with four questions: who can reach what, what happens when a part or an AZ fails, where the bottleneck is, and what is paid for but not used"
  - Most scenarios are variations of six architectures — a multi-AZ web application, a serverless API, event-driven processing, a data lake, a hybrid network and a multi-account landing zone
  - Single points of failure hide in the small parts — one NAT gateway, one instance that runs the scheduled jobs, a Single-AZ database, a DNS record without a health check
  - Requirement phrases point to features — decouple to SQS, fan out to SNS or EventBridge, fixed IP addresses worldwide to Global Accelerator, ad hoc SQL on S3 to Athena, rotated credentials to Secrets Manager
  - The best answer meets every requirement with the fewest moving parts; every extra component costs money and can fail
pretest: [rev-single-points, rev-landing-zone]
labs: [capstone]
---

You have now met well over a hundred services and features. The exam rarely asks about one of
them in isolation: it describes a workload and asks for the change that best meets a requirement.
This lesson steps back to look at whole architectures — how to review one, the six shapes that
most scenarios take, and a decoder from the phrases in a question to the services they point to.
The capstone lab applies all of it to an order platform that went live in a hurry.

## Review an architecture pillar by pillar

The Well-Architected Framework turns a review into questions. For the four exam domains, four
questions find most problems:

| Domain | Ask | Typical findings | Typical fixes |
|---|---|---|---|
| **Secure** | Who and what can reach each part, and is the data protected? | Ports open to `0.0.0.0/0`, wildcard IAM policies, long-term access keys, unencrypted data, public buckets, IMDSv1 | Security group references, private subnets, least-privilege roles, KMS keys, TLS, Block Public Access, IMDSv2 |
| **Resilient** | What happens when an instance, an AZ or a deployment fails? | One instance or AZ, one NAT gateway, Single-AZ databases, no health checks, long synchronous chains, untested backups | Multi-AZ Auto Scaling with ELB health checks, Multi-AZ databases, queues between tiers, point-in-time recovery, AWS Backup, dead-letter queues |
| **Performant** | Where is the bottleneck when demand doubles? | Fixed capacity, scaling on the wrong metric, every read hitting the database, the wrong storage type | Scaling on the metric that saturates first, caches (CloudFront, ElastiCache, DAX), read replicas, the right EBS volume or file system |
| **Cost** | What is paid for but not used? | Idle or oversized instances, On-Demand prices for steady load, data in the wrong storage class, NAT and cross-AZ data transfer | Right-sizing, Savings Plans and Spot, lifecycle rules and Intelligent-Tiering, gateway endpoints, serverless for spiky or low traffic |

Follow one request from the user to the data and back, and ask the four questions at each hop.
Then look at everything that is **not** on the request path — scheduled jobs, NAT gateways, DNS
records, backups, the way administrators get in — because single points of failure and security
holes hide there.

:::exam
When a question describes an architecture and asks for the change that **MOST** improves
availability or security, look for the one part that breaks the pattern: the Single-AZ database
in an otherwise multi-AZ design, the one NAT gateway, the bucket without Block Public Access, the
instance that runs the nightly batch on its own.
:::

```question
id: rev-weakest-link
domain: resilient
prompt: >-
  A web application runs behind an Application Load Balancer in three AZs. Its Auto Scaling group
  spans the same AZs with a minimum of three instances, and its Aurora cluster has a writer and two
  replicas in different AZs. Every request calls an external payment provider on the internet
  through a single NAT gateway in the first AZ, which all private subnets route to. Which change
  MOST improves the application's availability?
choices:
  - text: Create a NAT gateway in each AZ and route each AZ's private subnets to the NAT gateway in the same AZ
    correct: true
  - text: Add a third Aurora replica
    why: The database already survives the loss of an AZ.
  - text: Raise the Auto Scaling group's minimum to six instances
    why: More instances still lose the payment provider when the NAT gateway's AZ fails.
  - text: Deploy a copy of the application in a second Region
    why: A large, expensive change; the single NAT gateway is the weak point within the Region.
explanation: >-
  A NAT gateway is redundant only inside its AZ. If its AZ fails, every AZ loses outbound
  access, so each AZ needs its own NAT gateway — which also avoids cross-AZ data transfer charges.
```

```card
id: c-rev-review
front: What four questions review any architecture?
back: Secure — who and what can reach each part, and is the data protected? Resilient — what happens when an instance, an AZ or a deployment fails? Performant — where is the bottleneck when demand doubles? Cost — what is paid for but not used? Ask them at every hop of a request, then for everything off the request path (jobs, NAT, DNS, backups, admin access).
```

## Six architectures you will meet again

### 1. A highly available web application

```mermaid
flowchart LR
  user([Users]) --> r53[Route 53]
  r53 --> cf[CloudFront<br/>with AWS WAF]
  cf -->|static files, OAC| s3[(S3)]
  cf --> alb[ALB<br/>public subnets, 2+ AZs]
  alb --> asg[Auto Scaling group<br/>private subnets, 2+ AZs]
  asg --> cache[(ElastiCache)]
  asg --> db[(Aurora<br/>writer and replicas)]
  asg -.->|credentials| sm[Secrets Manager]
```

- **Secure:** AWS WAF on the distribution; origin access control so S3 serves files only through
  CloudFront; HTTPS with ACM certificates; the ALB's security group as the only source the
  instances accept; instances in private subnets with IMDSv2 and a least-privilege role; database
  credentials from Secrets Manager with rotation.
- **Resilient:** an Auto Scaling group across at least two AZs with ELB health checks; Aurora
  replicas in other AZs to fail over to; sessions in ElastiCache or DynamoDB instead of on the
  instances; Route 53 failover routing to another Region when the RTO requires it.
- **Performant:** CloudFront caching; ElastiCache in front of the database; Aurora replicas for
  reads; target tracking on request count or CPU.
- **Cost:** Savings Plans for the baseline, Spot for extra stateless capacity, gateway endpoints
  instead of NAT for S3 and DynamoDB, lifecycle rules for old objects.

### 2. A serverless API

**API Gateway → Lambda → DynamoDB.** Amazon Cognito user pools sign users in, and API Gateway
rejects requests without a valid token before any function runs. Throttling and usage plans
protect the backend, and AWS WAF protects REST APIs. Slow work goes onto an SQS queue, so the API
answers in milliseconds. With Lambda and DynamoDB on-demand, cost follows traffic down to almost
nothing at night. Provisioned concurrency removes cold starts for latency-sensitive functions,
and RDS Proxy pools connections when functions must use a relational database.

### 3. Event-driven processing

Something happens — a file lands in S3, an order is placed, an instance changes state — and
consumers react without the producer knowing about them. S3 event notifications or EventBridge
rules start the work; SNS fans one event out to several SQS queues; each consumer scales on its
own queue's backlog; messages that keep failing land in dead-letter queues; Step Functions runs
multi-step workflows with retries, timeouts and approval steps. The design is **resilient** (a
slow consumer only grows its queue), **performant** (each consumer scales on its own) and
**cheap** (nothing runs while nothing happens). Make consumers idempotent: queues deliver at least
once.

### 4. An analytics pipeline and data lake

```mermaid
flowchart LR
  src[Apps and devices] --> kds[Kinesis Data Streams]
  src --> fh[Amazon Data Firehose]
  kds --> fh
  fh --> raw[(S3 raw zone)]
  raw -->|Glue ETL to Parquet| cur[(S3 curated zone)]
  cur --> cat[Glue Data Catalog<br/>Lake Formation permissions]
  cat --> ath[Athena]
  cat --> rs[Redshift]
  ath --> qs[QuickSight]
  rs --> qs
```

Kinesis Data Streams when several consumers need the records in order and with replay; Data
Firehose when the goal is to deliver data to S3, Redshift or OpenSearch with the least
operations. S3 is the storage layer: columnar formats such as Parquet and partitions by date make
Athena queries faster and cheaper. Lake Formation grants access to databases, tables, columns
and rows; Redshift serves dashboards that need fast, consistent SQL over large data; EMR runs
Spark when the team needs its own frameworks.

### 5. A hybrid network

**Direct Connect** gives consistent bandwidth and latency, with a **Site-to-Site VPN** as a
cheaper backup (or a second Direct Connect location for the highest resilience). A Direct Connect
gateway and a **Transit Gateway** connect many VPCs and Regions. **Route 53 Resolver** inbound and
outbound endpoints resolve names in both directions. For data: **DataSync** for online transfers,
offline transfer (Snowball Edge in exam questions) when the network is too slow, **Storage
Gateway** when on-premises applications keep their file, volume or tape interfaces, and **DMS**
for databases.

### 6. A multi-account landing zone

**AWS Organizations** groups accounts into OUs, and **Control Tower** sets up the landing zone,
with a log archive account, an audit account and controls. **SCPs** set the maximum permissions
of identities in member accounts, **RCPs** the maximum permissions on their resources, and **IAM
Identity Center** signs the workforce in with their corporate identities. GuardDuty, Security
Hub, Macie and Inspector run in every account, managed by a delegated administrator in the
security account. A network account shares a Transit Gateway or subnets through **AWS RAM**.
Budgets and cost allocation tags give each team its own numbers.

```question
id: rev-partner-encrypted-objects
type: multi
prompt: >-
  A partner's application runs in the partner's own AWS account under an IAM role. It must read
  the objects under the `partner/` prefix of a company bucket. The bucket uses SSE-KMS with a
  customer managed key, and the company won't change how its data is encrypted. The partner's
  role already allows the S3 and KMS actions it needs. Which TWO changes must the company make?
  (Choose TWO.)
choices:
  - text: Add a statement to the bucket policy that allows the partner's role s3:GetObject on the partner/ prefix
    correct: true
  - text: Add a statement to the key policy that allows the partner's role kms:Decrypt
    correct: true
  - text: Switch the bucket's default encryption to SSE-S3
    why: Changes the encryption the company requires, and existing objects stay encrypted with the KMS key.
  - text: Create an IAM user for the partner in the company account and send the access keys
    why: Long-term keys to share and rotate; cross-account roles exist to avoid this.
  - text: Share the bucket with the partner's account through AWS RAM
    why: RAM doesn't share general purpose S3 buckets; bucket policies grant cross-account access.
explanation: >-
  Cross-account access needs both sides to allow it: the partner's identity policy, and the
  resource policies in the company account. With SSE-KMS, that means the bucket policy for the
  object and the key policy for decrypting it.
```

## The keyword decoder

Exam questions are written in business language, but certain phrases point straight to a service
or feature. Use the decoder to form a hypothesis, then check it against every requirement.

| When the question says… | Think of… |
|---|---|
| decouple tiers, absorb spikes, never lose an order | **SQS** (FIFO for strict order and exactly-once processing) |
| one event, several independent consumers | **SNS** to SQS fan-out, or **EventBridge** rules |
| react to AWS or SaaS events, route by content | **EventBridge** |
| multi-step workflow with retries, waits or human approval | **Step Functions** |
| real-time stream, ordered by key, several consumers, replay | **Kinesis Data Streams** |
| load streaming data into S3, Redshift or OpenSearch with least effort | **Amazon Data Firehose** |
| ad hoc SQL on files in S3, pay per query | **Athena** (with Parquet and partitions) |
| fast SQL dashboards over large structured data | **Redshift** |
| key-value access at any scale in single-digit milliseconds | **DynamoDB** |
| microsecond reads for DynamoDB | **DAX** |
| cache query results or user sessions | **ElastiCache** |
| MySQL or PostgreSQL compatible, fast failover, up to 15 replicas | **Aurora** |
| local reads worldwide, fast failover to another Region | **Aurora Global Database**, **DynamoDB global tables** |
| unpredictable or intermittent relational load | **Aurora Serverless v2** |
| fixed IP addresses for a global application, TCP or UDP | **Global Accelerator** |
| deliver content from close to users worldwide | **CloudFront** |
| SQL injection, cross-site scripting, rate limits | **AWS WAF** |
| DDoS response team and cost protection | **Shield Advanced** |
| private access to S3 or DynamoDB from a VPC at no charge | **gateway endpoint** |
| private access to other AWS services, or to a service in another VPC | **interface endpoint** (PrivateLink) |
| connect many VPCs and on-premises networks | **Transit Gateway** |
| dedicated, consistent connection to on-premises | **Direct Connect** (VPN as backup or for encryption) |
| shared file system for Linux instances | **EFS** |
| Windows file shares with Active Directory | **FSx for Windows File Server** |
| HPC file system linked to S3 | **FSx for Lustre** |
| highest IOPS for one instance | **EBS io2 Block Express** (instance store if the data is temporary) |
| rotate database credentials automatically | **Secrets Manager** |
| configuration values and feature flags | **Systems Manager Parameter Store**, **AppConfig** |
| find personal data in S3 | **Macie** |
| detect threats from account, network and DNS activity | **GuardDuty** |
| scan instances, container images and functions for vulnerabilities | **Inspector** |
| who did what, and when | **CloudTrail** |
| what changed, and is it compliant | **AWS Config** |
| nobody can delete it, not even the root user | **S3 Object Lock** or **Backup Vault Lock** in compliance mode |
| employees sign in to many accounts with corporate identities | **IAM Identity Center** |
| app users sign up and sign in | **Cognito user pools** (identity pools for AWS credentials) |
| migrate a database with minimal downtime | **DMS** with change data capture |
| petabytes, slow network, deadline in weeks | offline transfer (**Snowball Edge** in exam questions) |
| least operational overhead | managed and serverless services |
| minimal changes to the application | the same engine or protocol, managed (RDS for the same database, EFS or FSx for the same file protocol) |

:::warning
The decoder gives you a hypothesis, not an answer. A question that says *"real time"* and
*"several consumers"* but also *"with the least operational overhead"* and *"into S3"* may still
be Firehose. Check the hypothesis against every requirement before you choose.
:::

```card
id: c-rev-fewest-parts
front: Two options both meet every requirement. Which one wins?
back: The one the qualifier favors — the cheapest for MOST cost-effective, the most managed for LEAST operational overhead, the smallest change for MINIMAL changes. When the qualifier doesn't separate them, choose the one with fewer moving parts — each extra component costs money, needs operating and can fail.
```

```reflect
prompt: >-
  Pick one of the six reference architectures and describe it from memory: its main services, one
  thing each exam domain adds to it, and its most likely single point of failure if it is built in
  a hurry.
answer: >-
  For example, the serverless API — API Gateway, Lambda and DynamoDB. Secure — Cognito user pool
  tokens validated by API Gateway, least-privilege execution roles, WAF on REST APIs. Resilient —
  every service is multi-AZ by default; SQS with a dead-letter queue for slow work, and DynamoDB
  point-in-time recovery. Performant — provisioned concurrency for latency, DAX for hot reads.
  Cost — on-demand billing that follows the traffic. Built in a hurry, the weak point is often a
  synchronous call to a slow downstream system instead of a queue, or a relational database
  without RDS Proxy that runs out of connections when Lambda scales.
```
