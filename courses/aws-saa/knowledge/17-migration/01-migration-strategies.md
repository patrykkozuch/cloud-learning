---
title: Migration strategies, servers and databases
minutes: 30
objectives:
  - Pick one of the 7 Rs for each application in a portfolio
  - Discover servers and their dependencies to plan migration waves
  - Rehost servers with AWS Application Migration Service and minimal downtime
  - Migrate homogeneous and heterogeneous databases with AWS DMS
key_points:
  - The 7 Rs are retire, retain, rehost, relocate, replatform, repurchase and refactor; most large migrations rehost first and modernize later
  - Discovery collects server inventory, utilization and network dependencies, so dependent servers move in the same wave
  - Application Migration Service replicates servers continuously at block level, so cutover takes minutes and test launches cost little
  - AWS DMS copies the data and then replicates ongoing changes, keeping the source live until cutover
  - Engine changes need schema and code conversion first, with DMS Schema Conversion or the AWS Schema Conversion Tool
pretest: [mig-rehost-deadline, dms-minimal-downtime]
---

## Phases and the 7 Rs

Large migrations go through three phases: **assess** (inventory and business case), **mobilize**
(a landing zone, detailed discovery, a migration plan and a pilot), and **migrate and modernize**
(moving applications in **waves** of related servers).

For each application, the portfolio assessment picks one of the **7 Rs**:

| Strategy | What happens | Example |
|---|---|---|
| **Retire** | Turn it off | A reporting tool nobody has opened in a year |
| **Retain** | Keep it where it is, for now | An application with a hardware dependency, or due for replacement next year |
| **Rehost** ("lift and shift") | Move servers as they are to EC2 | 300 VMs before a data center lease ends |
| **Relocate** | Move a whole hypervisor platform without changing the VMs | VMware clusters to Amazon EVS |
| **Replatform** ("lift and reshape") | A few changes to use managed services, same architecture | Self-managed MySQL to Amazon RDS; an app server to Elastic Beanstalk |
| **Repurchase** ("drop and shop") | Replace with a SaaS product | An on-premises CRM to a SaaS CRM |
| **Refactor** (re-architect) | Rebuild for the cloud | A monolith split into containers and Lambda functions |

Rehosting is fastest and still pays off — right-sized instances, no hardware refresh — and it's
easier to modernize an application once it runs in AWS. Refactoring brings the most benefit
but takes the most time.

```question
id: mig-replatform-db
prompt: >-
  A company migrates an application whose database runs on a self-managed MySQL server. It wants to
  stop patching and backing up the database itself, without changing the application's code or
  architecture. Which migration strategy describes the database move?
choices:
  - text: Replatform, to Amazon RDS for MySQL
    correct: true
  - text: Rehost, to MySQL on an EC2 instance
    why: The team would still patch and back up the database itself.
  - text: Refactor, to Amazon DynamoDB
    why: A different data model means changing the application's code.
  - text: Repurchase, to a SaaS database
    why: Repurchasing replaces an application with a SaaS product.
explanation: >-
  Replatforming makes targeted changes, such as moving to a managed database engine of the same
  type, without re-architecting the application.
```

## Discovery and planning

Before planning waves you need an inventory: servers, their specifications and utilization,
installed software, and the **network connections between them**, so servers that depend on
each other move together.

- **AWS Application Discovery Service** collected this data with an **agentless collector** (an
  appliance in VMware vCenter) or **agents** on each server, and **AWS Migration Hub** tracked
  migrations across tools. Both appear in the exam guide but have been closed to new customers
  since November 2025.
- **AWS Transform** (2025) is their successor: its **discovery tool**, an appliance in VMware, collects
  inventory, utilization and dependencies; **assessments** turn the inventory into a business
  case with right-sized instances and costs; and for VMware it maps dependencies, plans waves and
  converts the network configuration to VPCs, using AI agents.

## Rehosting with AWS Application Migration Service

**AWS Application Migration Service (MGN)** is the main rehosting tool, for physical servers,
VMware and Hyper-V VMs, and servers in other clouds:

```mermaid
flowchart LR
  subgraph dc[Data center]
    src[Source server<br/>with replication agent]
  end
  subgraph aws[AWS account]
    stage[Staging area subnet:<br/>replication servers,<br/>low-cost EBS volumes]
    test[Test instance]
    cut[Cutover instance]
  end
  src -->|continuous block-level<br/>replication| stage
  stage -->|launch for testing| test
  stage -->|launch at cutover| cut
```

1. Install the replication agent on each source server. MGN replicates the disks **continuously,
   at block level**, into a low-cost staging area in your account.
2. **Launch test instances** from the replicated data whenever you like, without affecting the
   source or the replication.
3. At **cutover**, stop the application, let the last changes replicate, and launch the cutover
   instances: downtime is minutes, not hours.
4. **Post-launch actions** can install the Systems Manager agent or other software
   automatically.

MGN is free for 90 days of replication per server; you pay for the staging resources and
instances. The same replication technology protects running servers in **AWS Elastic Disaster
Recovery**, covered in the resilience module.

**Relocating VMware:** to move VMware environments without converting VMs, **Amazon Elastic
VMware Service (EVS)** runs VMware Cloud Foundation inside your own VPC on EC2 bare-metal
instances, and VMware Cloud on AWS is offered by Broadcom. Both keep the team's VMware tools.

## Migrating databases with AWS DMS

**AWS Database Migration Service** moves data between databases while the source stays in use:

- A **replication instance** (or **DMS Serverless**, which scales capacity automatically) runs
  **tasks** that copy the existing data (**full load**) and then apply ongoing changes (**change
  data capture**, CDC) until you cut over. Downtime is only the switch of the application's
  connection.
- A **Multi-AZ** replication instance keeps the migration running if an AZ fails, and
  **validation** compares source and target rows.
- Sources and targets include the commercial and open-source engines, Aurora, and targets such as
  **S3** (a data lake fed by CDC), Redshift, DynamoDB, OpenSearch and Kinesis.

**Homogeneous** migrations (MySQL to Aurora MySQL, PostgreSQL to RDS for PostgreSQL) use DMS's
native, serverless tooling — or the engine's own tools. **Heterogeneous** migrations (Oracle or
SQL Server to Aurora PostgreSQL) first convert the schema, views, stored procedures and
functions: **DMS Schema Conversion** does it in the console, and the downloadable **AWS Schema
Conversion Tool (SCT)** also converts data warehouses such as Teradata to Redshift. Code they
can't convert is flagged for manual work. Then DMS moves the data.

:::exam Exam tip
*"Migrate a database with minimal downtime"* → **DMS** with full load and **CDC**. *"Different
engine"* → convert the schema with **DMS Schema Conversion or SCT**, then **DMS**. *"Lift and
shift many servers with minimal downtime"* → **Application Migration Service**. *"Find servers,
utilization and dependencies to plan waves"* → **Application Discovery Service** (now the AWS
Transform discovery tool).
:::

```card
id: c-7rs
front: What are the 7 Rs of migration?
back: Retire (turn off), retain (keep for now), rehost (lift and shift to EC2), relocate (move the hypervisor platform, e.g. VMware to EVS), replatform (small changes for managed services, e.g. to RDS), repurchase (move to SaaS), refactor (re-architect for the cloud).
```

```card
id: c-dms
front: How does AWS DMS migrate with minimal downtime?
back: A replication instance (or DMS Serverless) runs a full load, then change data capture keeps the target in sync while the source stays live; cut over by switching connections. Different engines need schema and code conversion first (DMS Schema Conversion or SCT). Use Multi-AZ for resilience.
```

```reflect
prompt: >-
  A company's data center lease ends in five months. It runs 400 VMs: web and application servers,
  six Oracle databases, a file server and a few tools nobody seems to use. How would you plan the
  migration?
answer: >-
  Run discovery first (the AWS Transform discovery tool) to get utilization and dependencies, and
  build waves of servers that talk to each other. Retire what has no users. With a hard deadline,
  rehost most servers with Application Migration Service — replication runs in the background,
  each wave is tested on test instances, and cutover takes minutes. Move the Oracle databases with
  DMS (full load plus CDC); keep them on Oracle (RDS for Oracle) for now unless the team has time to
  convert schemas to Aurora PostgreSQL, which can be a later replatforming step. Copy the file
  server's data with DataSync to FSx or EFS. Modernize after the lease ends.
```
