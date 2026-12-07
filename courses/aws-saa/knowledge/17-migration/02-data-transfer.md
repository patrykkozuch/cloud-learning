---
title: Data transfer and hybrid storage
minutes: 30
objectives:
  - Estimate transfer times and choose between online and offline transfer
  - Move and synchronize file and object data with AWS DataSync
  - Give on-premises applications file, block and tape storage in AWS with Storage Gateway
  - Exchange files with partners over SFTP, FTPS and AS2 with Transfer Family
key_points:
  - A 1 Gbps link moves at most about 10 TB a day; when the network can't meet the deadline, transfer the data on physical devices
  - DataSync copies NFS, SMB, HDFS and object storage to S3, EFS and FSx on a schedule, incrementally, with verification, and copies between clouds without an agent
  - S3 File Gateway presents buckets as NFS or SMB shares with a local cache; Volume Gateway gives iSCSI volumes; Tape Gateway replaces tape libraries
  - Transfer Family runs managed SFTP, FTPS, FTP and AS2 endpoints in front of S3 and EFS, so partners keep their tools
  - Snowball Edge devices take no new customers; offline transfers now use AWS Data Transfer Terminals or partner devices
pretest: [datasync-nfs-migration, transfer-family-partners]
---

## Online or offline?

Start with arithmetic. A link of 1 Gbps carries 125 MB per second, about **10 TB per day** —
if nothing else uses it. In practice, plan for 70 to 80 % of the link:

| Data | 100 Mbps | 1 Gbps | 10 Gbps |
|---|---|---|---|
| 10 TB | about 12 days | 1 to 1.5 days | a few hours |
| 100 TB | about 4 months | about 2 weeks | 1 to 1.5 days |
| 1 PB | years | about 4 months | about 2 weeks |

If the result misses the deadline, or the migration would starve production traffic for weeks,
transfer the data **offline** — or get more bandwidth, such as an AWS Direct Connect connection,
which also suits large ongoing transfers.

## AWS DataSync

**DataSync** is the online service for moving and synchronizing **files and objects**:

- **Sources and destinations:** NFS and SMB file servers, HDFS, self-managed object storage, other
  clouds (Azure Blob Storage, Google Cloud Storage and more), and AWS storage: **S3** (any storage
  class), **EFS** and every **FSx** file system.
- **Agents:** for on-premises storage, a DataSync agent runs as a VM next to the data. Transfers
  between AWS storage services, and **Enhanced mode** transfers from other clouds, need no agent.
- **How it moves data:** parallel transfers with encryption in transit, scheduled tasks that copy
  only what changed, include and exclude filters, bandwidth limits so business traffic isn't
  starved, and **verification** that the data arrived intact. Metadata such as permissions and
  timestamps is preserved.
- **Network:** over the internet, a VPN or **Direct Connect**, privately through a VPC interface
  endpoint.

Typical uses: migrating a NAS to EFS or FSx, moving cold files to S3 Glacier storage classes to
free on-premises storage, replicating data to AWS for disaster recovery, and copying data between
clouds or AWS Regions.

**Other online options:** for single large files to S3, the AWS CLI already uses parallel
**multipart uploads**; for users far from the bucket's Region, **S3 Transfer Acceleration**
routes uploads through edge locations over the AWS network.

## Offline transfer

The **AWS Snow Family** — rugged **Snowball Edge** devices shipped to your site, loaded with
up to hundreds of terabytes encrypted with KMS keys, and shipped back for import into S3 — is still
in the exam guide. AWS no longer offers Snow devices to new customers (since November 2025).
New offline transfers use:

- **AWS Data Transfer Terminals** — secure AWS locations where you bring your own storage devices
  and upload over a high-speed connection to AWS;
- partner offline transfer services from AWS Marketplace.

For edge computing in disconnected or remote sites, the replacement is **AWS Outposts**.

:::exam Exam tip
*"Hundreds of terabytes or petabytes, limited bandwidth, deadline in weeks"* → **offline
transfer** (Snowball Edge in exam questions). *"Migrate or synchronize file data over the
network, with scheduling and verification"* → **DataSync**. *"Large uploads from far away to
S3"* → **S3 Transfer Acceleration**.
:::

## AWS Storage Gateway

**Storage Gateway** connects on-premises applications to AWS storage through standard storage
protocols. The gateway runs as a VM in your data center (or as an EC2 instance), keeps a local
**cache** for low-latency access, and stores the data in AWS:

| Gateway | Protocol | Data in AWS | Typical use |
|---|---|---|---|
| **S3 File Gateway** | NFS, SMB | Objects in S3, one per file | Shares whose files should land in S3 for analytics, backups or archives; lifecycle rules apply |
| **Volume Gateway, cached** | iSCSI | Volumes in S3, recent data cached locally | Block storage for on-premises servers, most data in AWS |
| **Volume Gateway, stored** | iSCSI | Full copy on premises, asynchronous backups to AWS as EBS snapshots | Low-latency access to all data, with off-site backups for recovery |
| **Tape Gateway** | iSCSI virtual tape library | Virtual tapes in S3, archived to S3 Glacier Flexible Retrieval or Deep Archive | Replace physical tapes without changing the backup software |

Storage Gateway is for **ongoing hybrid** use; DataSync is for **moving** data. A common
combination: DataSync migrates the existing files once, and a File Gateway gives the
on-premises applications that remain access to them.

```question
id: sgw-tape-replacement
domain: cost
prompt: >-
  A company backs up its on-premises servers to a physical tape library with commercial backup
  software. The library is near its end of life, tapes are shipped off site every week, and backups
  must be kept for 7 years. The company wants to stop managing tapes without changing its backup
  software. What is the MOST cost-effective solution?
choices:
  - text: Tape Gateway, with virtual tapes archived to S3 Glacier Deep Archive
    correct: true
  - text: S3 File Gateway, with the backup software writing files to an SMB share
    why: Means reconfiguring the backup jobs; the software is built around tapes.
  - text: Volume Gateway stored volumes, with EBS snapshots kept for 7 years
    why: Block volumes and snapshots cost far more than archived tapes for 7-year retention.
  - text: A new physical tape library
    why: Keeps the tape handling the company wants to stop.
explanation: >-
  Tape Gateway presents a virtual tape library that backup software already supports; archived
  tapes move to Deep Archive, the cheapest storage for data kept for years.
```

## AWS Transfer Family

Many business partners exchange files over **SFTP**, **FTPS**, **FTP** or **AS2** (common for
EDI). **Transfer Family** runs managed, highly available endpoints for these protocols with
**S3 or EFS** as the storage, so partners keep their existing clients and scripts:

- **Users** are managed by the service (SSH keys), by AWS Directory Service, or by a **custom
  identity provider** (a Lambda function or API Gateway).
- **Endpoints** are public, or in a VPC — internal, or internet-facing with **Elastic IP
  addresses** that partners can add to their firewall allow lists.
- **Managed workflows** process each upload (copy, tag, decrypt, run a Lambda function);
  **connectors** send files to partners' SFTP and AS2 servers; **web apps** let business users
  browse and transfer files in a browser.

| You need to… | Use |
|---|---|
| Migrate or regularly copy file and object data over the network | **DataSync** |
| Move data that the network can't carry in time | **Offline transfer** (Snowball Edge; now Data Transfer Terminals or partners) |
| Give on-premises applications NFS, SMB, iSCSI or tape access to AWS storage | **Storage Gateway** |
| Receive or send files with partners over SFTP, FTPS, FTP or AS2 | **Transfer Family** |
| Migrate databases | **DMS** |
| Migrate servers | **Application Migration Service** |

```card
id: c-storage-gateway
front: Which Storage Gateway type?
back: S3 File Gateway — NFS or SMB shares stored as S3 objects, with a local cache. Volume Gateway cached — iSCSI volumes in AWS, hot data cached locally. Volume Gateway stored — all data local, backed up to AWS as EBS snapshots. Tape Gateway — virtual tape library for backup software, archived to Glacier storage classes.
```

```card
id: c-transfer-time
front: How long does it take to move 100 TB over 1 Gbps?
back: About 10 TB a day at full speed, so 10 days at best and about two weeks at a realistic 70 to 80 % utilization. Over 100 Mbps it's about four months — time for an offline transfer.
```

```reflect
prompt: >-
  A media company must move 600 TB from an on-premises NAS to Amazon S3 within six weeks. It has a
  1 Gbps internet link that the business also needs, and editors keep adding about 1 TB of new
  files a day during the migration. How would you do it?
answer: >-
  At a realistic 8 TB a day, the network would need about 75 days for the bulk data alone, and would
  be saturated the whole time — too slow and too disruptive. Move the bulk offline: copy it to
  storage devices and upload them at an AWS Data Transfer Terminal (or a partner service). Then
  run DataSync over the network, scheduled and bandwidth-limited, to copy the files added or
  changed since the devices were loaded — about 1 TB a day fits easily — and run a final
  incremental sync at cutover. A Direct Connect connection would also help if the company keeps
  sending data to AWS after the migration.
```
