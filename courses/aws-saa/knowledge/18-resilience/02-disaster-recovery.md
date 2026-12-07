---
title: Disaster recovery strategies and backups
minutes: 35
objectives:
  - Define RTO and RPO and derive a disaster recovery strategy from them and the budget
  - Design backup and restore, pilot light, warm standby and multi-site active/active architectures
  - Centralize, copy, lock and test backups with AWS Backup
  - Recover servers in minutes with AWS Elastic Disaster Recovery
key_points:
  - RPO is how much data you can lose, RTO how long you can be down; lower values cost more
  - Backup and restore costs least (hours); pilot light keeps data live and infrastructure off (tens of minutes); warm standby runs a smaller copy (minutes); multi-site active/active runs everywhere (near zero)
  - AWS Backup centralizes plans across services and accounts, copies across Regions and accounts, and locks vaults against deletion
  - Elastic Disaster Recovery replicates servers continuously for an RPO of seconds and an RTO of minutes, at a low standby cost
  - A DR plan needs infrastructure as code, enough quotas in the recovery Region, a failover mechanism that doesn't depend on the failed Region, and regular tests
pretest: [dr-backup-restore, dr-warm-standby]
labs: [backup-and-dr]
---

## RTO and RPO

Two numbers drive every disaster recovery (DR) design:

- **Recovery point objective (RPO)** — how much data, measured in time, the business can afford
  to lose: the time between the last recoverable copy and the disaster.
- **Recovery time objective (RTO)** — how long the workload may be unavailable before it's back.

```mermaid
flowchart LR
  last[Last copy<br/>of the data] -->|RPO: data lost| disaster((Disaster))
  disaster -->|RTO: downtime| back[Service<br/>restored]
```

Lower values cost more, so they come from the business impact of an outage, not from a wish for
zero. A disaster here means losing a whole Region or the data itself (corruption, deletion,
ransomware). Multi-AZ designs handle AZ failures; DR handles what Multi-AZ can't.

## Four strategies

| Strategy | What runs in the recovery Region | RPO / RTO | Cost |
|---|---|---|---|
| **Backup and restore** | Nothing but copied backups; infrastructure is rebuilt from code | Hours / hours | $ |
| **Pilot light** | Data replicated continuously; servers switched off or not yet created | Seconds to minutes / tens of minutes | $$ |
| **Warm standby** | A complete but scaled-down copy that serves traffic | Seconds / minutes | $$$ |
| **Multi-site active/active** | Full capacity, serving users in every Region | Near zero / near zero | $$$$ |

```mermaid
flowchart LR
  br[Backup and restore] --> pl[Pilot light] --> ws[Warm standby] --> aa[Multi-site<br/>active/active]
  br -.- note1[cheaper, slower recovery]
  aa -.- note2[faster recovery, more cost]
```

- **Backup and restore** — back up (AWS Backup, snapshots, S3 replication) and copy to the other
  Region; on disaster, deploy the infrastructure from CloudFormation or Terraform and restore the
  data. Recovery takes hours, partly because restores of large databases take time.
- **Pilot light** — the "always-on" core is the **data**: an Aurora Global Database secondary,
  an RDS cross-Region read replica, DynamoDB global tables, S3 replication. Everything else exists
  as code, AMIs and Auto Scaling groups at zero; on disaster, promote the database and scale out.
- **Warm standby** — the whole stack runs in the recovery Region at a smaller size and could take
  traffic right away; on disaster, scale it up. Handles test traffic all the time, so you know it
  works.
- **Multi-site active/active** — every Region serves users (Route 53 latency or geolocation
  routing), with data replicated both ways — DynamoDB global tables, Aurora DSQL — and capacity to
  absorb a lost Region's traffic.

**Failing over:** Route 53 failover records with health checks, or **ARC Region switch** plans,
switch traffic without editing DNS in the failed Region (the control plane), as covered in the
edge networking module. Keep the recovery Region's **service quotas** (instances, IPs, database
capacity) high enough for the full load, copy AMIs and container images there, keep secrets and
KMS keys replicated, and **test failover regularly** — an untested plan rarely works.

## Replicating data across Regions

| Data | Cross-Region option | Typical RPO |
|---|---|---|
| S3 objects | Cross-Region Replication; Replication Time Control for an SLA | 15 minutes with RTC |
| DynamoDB | Global tables (multi-Region strong consistency for zero RPO) | Seconds, or zero |
| Aurora | Aurora Global Database, managed failover | About a second |
| RDS | Cross-Region read replica; cross-Region automated backups | Minutes |
| EBS, AMIs | Snapshot and AMI copy (Data Lifecycle Manager, AWS Backup) | The copy schedule |
| EFS, FSx | EFS replication; FSx backups copy, ONTAP SnapMirror | Minutes |
| Secrets, keys | Secrets Manager replicas, multi-Region KMS keys | Seconds |

## AWS Backup

**AWS Backup** centralizes backups for EC2 and EBS, RDS and Aurora, DynamoDB, EFS, FSx, S3,
Storage Gateway volumes, DocumentDB, Neptune and more:

- **Backup plans** set the schedule, retention and lifecycle (moving older backups to cold storage
  where the service supports it); **selections** pick resources by tag or ARN.
- **Vaults** store recovery points, encrypted with KMS keys. **Copy actions** send copies to a
  vault in another **Region** or another **account** — ideally a dedicated backup account in the
  organization, so a compromised production account can't reach them.
- **Vault Lock** enforces minimum and maximum retention. In **governance mode**, privileged users
  can still remove the lock; in **compliance mode**, after a cooling-off period, nobody can — not
  even the root user — which satisfies WORM requirements.
- **Logically air-gapped vaults** are always locked, keep their recovery points isolated from
  your account, and can be shared with a recovery account through AWS RAM; **multi-party
  approval** lets a team of trusted people restore access to them even if the owning account is
  compromised.
- **Restore testing** restores recovery points on a schedule and validates them; **Backup Audit
  Manager** reports whether resources are backed up according to your policies; **backup
  policies** in AWS Organizations apply plans to every account.

## AWS Elastic Disaster Recovery

**Elastic Disaster Recovery (DRS)** protects servers — on premises, in other clouds, or EC2 in
another Region — with the same continuous block-level replication as Application Migration
Service. Replicated data waits in a low-cost **staging area**; on disaster (or a drill), DRS
launches recovery instances from any recent point in time. RPO is **seconds**, RTO **minutes**,
and you pay mostly for the staging storage — pilot-light cost with near warm-standby recovery.
When the source is healthy again, DRS **fails back**.

```question
id: dr-pilot-light-choice
prompt: >-
  A company runs a web application on EC2 instances with an Amazon Aurora MySQL database in
  us-east-1. Its DR requirements are an RPO of 1 minute and an RTO of 1 hour if the Region fails.
  The company wants to keep the cost of the recovery Region as low as possible. Which strategy
  should a solutions architect recommend?
choices:
  - text: Pilot light — an Aurora Global Database secondary in the recovery Region, with AMIs and infrastructure as code ready to launch the application tier
    correct: true
  - text: Backup and restore — nightly snapshots copied to the recovery Region
    why: Nightly snapshots mean up to a day of lost data.
  - text: Multi-site active/active — the full application serving users in both Regions
    why: Meets the targets at the highest cost.
  - text: Warm standby — a scaled-down copy of the whole application running in the recovery Region
    why: Works, but running servers isn't needed for a one-hour RTO.
explanation: >-
  The database replicates within about a second, which meets the RPO; launching and scaling the
  application tier from code and AMIs fits within an hour, while the standby costs little.
```

:::exam Exam tip
Read the RTO, the RPO and "most cost-effective". **Hours and hours** → backup and restore.
**Minutes of data, an hour or less of downtime, low cost** → pilot light. **Minutes of
downtime** → warm standby. **"No downtime", "users in several Regions"** → multi-site
active/active. **Servers, RPO in seconds, low cost** → Elastic Disaster Recovery. **Backups that
nobody can delete** → Vault Lock in compliance mode, in a separate account.
:::

```card
id: c-dr-strategies
front: The four DR strategies, from cheapest to fastest?
back: Backup and restore (RPO/RTO hours) — pilot light (data replicated live, servers off; RTO tens of minutes) — warm standby (scaled-down full copy running; RTO minutes) — multi-site active/active (full capacity everywhere; near zero).
```

```card
id: c-rpo-rto
front: RPO or RTO?
back: RPO (recovery point objective) — how much data can be lost, the time since the last recoverable copy. RTO (recovery time objective) — how long the service can be down before it's restored.
```

```reflect
prompt: >-
  An internal reporting application can be down for a day, and losing a day of data is acceptable,
  but the company must keep monthly backups for seven years for auditors, and ransomware is the
  top risk. Design its DR and backup approach.
answer: >-
  Backup and restore is enough for an RTO and RPO of a day: an AWS Backup plan with daily backups
  (kept 35 days) and monthly backups (kept 7 years, moved to cold storage), with the application
  stack in CloudFormation or Terraform to rebuild it in another Region. Against ransomware, copy
  the backups to a vault in a separate backup account and another Region, lock it in compliance
  mode — or use a logically air-gapped vault — so stolen production credentials can't delete them,
  and prove restores with restore testing. Backup Audit Manager reports to auditors that every
  resource is covered.
```
