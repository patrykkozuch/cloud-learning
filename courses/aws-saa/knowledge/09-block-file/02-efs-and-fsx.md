---
title: Shared file systems — EFS and FSx
minutes: 30
objectives:
  - Design an Amazon EFS file system for availability, performance, cost and access control
  - Match a workload to FSx for Windows File Server, FSx for Lustre, FSx for NetApp ONTAP or FSx for OpenZFS
  - Choose between block, file and object storage for a scenario
key_points:
  - Amazon EFS is elastic NFS for Linux, with Regional (multi-AZ) and One Zone file systems and a mount target per AZ
  - EFS lifecycle policies move cold files to Infrequent Access and Archive and back to Standard on access
  - Elastic throughput (the default) suits spiky or unpredictable workloads; Archive requires it
  - EFS access points and file system policies give each application its own directory, POSIX identity and IAM controls
  - FSx for Windows File Server is SMB with Active Directory, NTFS permissions and DFS — the choice for Windows shares
  - FSx for Lustre is for HPC and ML, and links to S3 — scratch for short jobs, persistent for long-running work
  - FSx for NetApp ONTAP serves NFS, SMB and iSCSI with NetApp features; FSx for OpenZFS serves NFS with ZFS snapshots and clones
pretest: [fs-efs-multi-az, fs-fsx-windows]
labs: [shared-file-storage]
---

EBS volumes belong to one instance in one AZ. When **many instances** — possibly in **several
AZs** — must read and write the **same files**, use a managed file system: Amazon EFS for Linux
NFS clients, or one of the four Amazon FSx file systems when you need a specific protocol, file
system or performance profile.

## Amazon EFS

Amazon EFS is a fully managed NFS (v4.0 and v4.1) file system for Linux clients: EC2 instances,
ECS and EKS containers, Fargate tasks and Lambda functions. It grows and shrinks automatically —
you pay for the storage you use, with nothing to provision.

```mermaid
flowchart LR
  subgraph AZa[AZ a]
    A1[EC2 / ECS / Lambda] --> MA[Mount target]
  end
  subgraph AZb[AZ b]
    B1[EC2 / ECS / Lambda] --> MB[Mount target]
  end
  MA --> FS[(EFS file system<br/>Regional)]
  MB --> FS
```

- **File system type.** **Regional** file systems store data redundantly across three or more AZs
  — they survive the loss of an AZ. **One Zone** file systems keep data in a single AZ for a lower
  price: good for development, or for data you can re-create.
- **Mount targets.** Clients connect through a **mount target** in their own AZ: an elastic network
  interface in a subnet, with a security group that must allow **NFS (TCP 2049)** from the
  clients. Create one in every AZ where clients run.
- **Storage classes.** New data lands in **Standard**. **Lifecycle policies** move files that have
  not been read for a while to **Infrequent Access** and then **Archive** (cheaper storage, with a
  per-GB charge to read), and can move a file back to Standard on its first access.
- **Throughput modes.** **Elastic** (the default) scales up and down with demand and bills per
  GB transferred — best for spiky or unpredictable workloads, and required for Archive.
  **Provisioned** sets a fixed throughput regardless of size, for steady high demand.
  **Bursting** ties throughput to the amount stored.
- **Performance modes.** **General Purpose** (the default) has the lowest latency and suits
  nearly every workload. **Max I/O** is a legacy option for massively parallel jobs, with higher
  latency; it is not available with Elastic throughput or One Zone.
- **Access control.** Security groups control the network path. **IAM** and a **file system
  policy** control who can mount, write, or use root access. **Access points** give each
  application its own entry point that enforces a POSIX user and group and a root directory.
- **Encryption.** At rest with AWS KMS — chosen **when you create** the file system (to encrypt an
  existing one, create a new encrypted file system and copy the data). In transit with TLS, using
  the EFS mount helper; a file system policy that denies requests when `aws:SecureTransport` is
  false enforces it.
- **Protection.** **AWS Backup** (the console turns automatic daily backups on for new file
  systems) and **EFS replication**, which keeps a read-only copy in another Region or account with an RPO and
  RTO measured in minutes.

:::exam
"Shared file system for **Linux** instances in **multiple AZs**", "content management system",
"home directories", "persistent storage for containers" → **EFS**. If the question stresses
lowest cost for data that does not need multi-AZ resilience → **EFS One Zone**. Files untouched
for months → **lifecycle policy** to IA and Archive. Windows clients or SMB → not EFS.
:::

```question
id: fs-cms-shared
domain: resilient
prompt: >-
  A content management system runs on EC2 instances in an Auto Scaling group across three AZs.
  Editors upload images that every instance must serve immediately. The design must keep working
  if an AZ fails. Where should the uploads be stored?
choices:
  - text: An Amazon EFS Regional file system with a mount target in each AZ, mounted by every instance
    correct: true
  - text: An EBS io2 volume with Multi-Attach enabled
    why: Multi-Attach works only for instances in the same AZ.
  - text: The instance store of each instance, synchronized with rsync
    why: Fragile, and instance store data disappears when instances are replaced.
  - text: An Amazon EFS One Zone file system
    why: One Zone stores data in a single AZ, so it does not survive an AZ failure.
explanation: A Regional EFS file system is shared by all instances and stores data across multiple AZs.
```

## Amazon FSx

Amazon FSx runs four popular file systems as managed services. Each is a fit for workloads that
need that file system's protocols or features.

| | Protocols | Clients | Choose it for |
|---|---|---|---|
| **FSx for Windows File Server** | SMB | Windows (and Linux, macOS) | Windows file shares with Active Directory, NTFS permissions, DFS Namespaces, shadow copies, deduplication |
| **FSx for Lustre** | Lustre | Linux | HPC, ML training, rendering, genomics: hundreds of GB/s, millions of IOPS, sub-millisecond latency |
| **FSx for NetApp ONTAP** | NFS, SMB, iSCSI | Linux, Windows, macOS | Moving NetApp workloads; multiprotocol access; SnapMirror, FlexClone, compression and deduplication |
| **FSx for OpenZFS** | NFS | Linux, Windows, macOS | Moving ZFS or Linux file servers; ZFS snapshots and instant clones; very low latency |

All four encrypt data at rest and support backups. Windows File Server, ONTAP and OpenZFS offer
**Multi-AZ** deployments with automatic failover; Lustre file systems run in one AZ.

**FSx for Windows File Server** joins your Active Directory — AWS Managed Microsoft AD or your own
— so users keep their Windows identities and NTFS ACLs. Choose SSD or HDD storage, Single-AZ or
Multi-AZ.

**FSx for Lustre** can link to an S3 bucket through a **data repository association**: objects
appear as files, are loaded the first time they are read, and changes can be exported back to
S3. **Scratch** file systems are cheap, temporary storage for short jobs — data is not replicated
and is lost if a server fails. **Persistent** file systems replicate data within the AZ for
long-running work. The **Intelligent-Tiering** storage class moves cold data to cheaper tiers
automatically.

**FSx for NetApp ONTAP** brings NetApp's features: multiprotocol volumes for Linux and Windows,
SnapMirror replication to and from on-premises NetApp systems, instant FlexClone copies, storage
efficiency, and automatic tiering of cold data to a cheaper capacity pool.

**FSx for OpenZFS** delivers up to a million IOPS with latency of a few hundred microseconds,
point-in-time snapshots and instant clones — a lift-and-shift target for on-premises ZFS and
other Linux NFS file servers.

```card
id: c-fs-fsx-picker
front: Match the FSx file system — Windows shares with AD; HPC with S3 data; NetApp or multiprotocol with iSCSI; ZFS snapshots and clones over NFS.
back: FSx for Windows File Server; FSx for Lustre; FSx for NetApp ONTAP; FSx for OpenZFS.
```

```question
id: fs-hpc-s3
prompt: >-
  A research team keeps 200 TB of genomic data in Amazon S3. Several times a month they run a
  two-day analysis on hundreds of Linux instances that needs a POSIX file system with
  sub-millisecond latency, then write results back to S3. Which storage gives the BEST performance
  at the lowest cost?
choices:
  - text: An FSx for Lustre scratch file system linked to the S3 bucket, created for each run and deleted afterwards
    correct: true
  - text: An FSx for Lustre persistent file system kept running all month
    why: Persistent is meant for long-running work; paying for it between runs wastes money.
  - text: An Amazon EFS file system with Provisioned throughput
    why: EFS cannot load data from S3 automatically and is not built for HPC-scale throughput.
  - text: FSx for Windows File Server with HDD storage
    why: SMB file shares for Windows, not HPC on Linux.
explanation: Lustre delivers HPC performance, loads S3 data on first read and exports results; scratch suits short jobs.
```

## Choosing block, file or object

| Need | Use |
|---|---|
| A disk for one instance (boot volume, database files) | **EBS** |
| Scratch space at local-disk speed, rebuildable | **Instance store** |
| Shared files for Linux clients across AZs | **EFS** |
| Windows shares, HPC, NetApp or ZFS features | **FSx** |
| Unlimited objects over HTTP, static content, data lakes, archives | **S3** |

Two ways blur the line between files and objects. **Mountpoint for Amazon S3** is an open-source
client that mounts a bucket for high-throughput reads and sequential writes, without full file
system semantics. **Amazon S3 Files** (2026), built on EFS, presents a bucket as a shared file
system that many compute resources can mount while the data stays in S3 and remains reachable
through the S3 API.

:::note
The old **Amazon FSx File Gateway** (a Storage Gateway type that cached FSx for Windows shares
on premises) is no longer offered to new customers. On-premises clients reach FSx and EFS over
AWS Direct Connect or Site-to-Site VPN.
:::

```reflect
prompt: A company stores 50 TB on an EFS Regional file system. Monitoring shows that 80% of the files have not been read in 90 days, but any of them can be requested at short notice. How would you cut the cost without changing the application?
answer: >-
  Add lifecycle policies — move files to Infrequent Access after, say, 30 days and to Archive after
  90 days, and move a file back to Standard on its first access. Archive needs Elastic
  throughput. The application keeps the same paths; reads of cold files just cost a little more
  and have slightly higher latency. If the data could be re-created and did not need multi-AZ
  resilience, One Zone would cut the price further.
```
