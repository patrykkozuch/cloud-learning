---
title: EBS and instance store
minutes: 25
objectives:
  - Pick an EBS volume type from IOPS, throughput, latency and cost requirements
  - Explain why EBS volumes are bound to one AZ and how snapshots move data across AZs, Regions and accounts
  - Encrypt EBS volumes, including existing unencrypted ones
  - Automate and cheapen snapshots with Data Lifecycle Manager, Fast Snapshot Restore and the snapshot archive tier
key_points:
  - EBS volumes are network block storage in one AZ, replicated within that AZ; instance store is local and ephemeral
  - gp3 is the default — 3,000 IOPS and 125 MiB/s included at any size, provisionable independently up to 80,000 IOPS and 2,000 MiB/s
  - io2 Block Express is for the most demanding databases — up to 256,000 IOPS, sub-millisecond latency, 99.999% durability, Multi-Attach
  - st1 and sc1 HDD volumes are cheap for large sequential throughput and cannot be boot volumes
  - Snapshots are incremental, stored regionally, and can be copied across Regions and accounts (with re-encryption)
  - To encrypt an unencrypted volume, snapshot it, copy the snapshot with encryption, and create a new volume
pretest: [blk-gp3-iops, blk-ebs-az]
---

An **EBS volume** is a network-attached block device: a disk for one EC2 instance (or a few, with
Multi-Attach) that keeps its data when the instance stops. It lives in **one Availability Zone**,
replicated within that AZ, and can only attach to instances in the same AZ.

## Volume types

| Type | Media | Max IOPS | Max throughput | Use for |
|---|---|---|---|---|
| **gp3** | SSD | 80,000 (3,000 included) | 2,000 MiB/s (125 included) | Default: boot volumes, most databases, dev and test |
| **gp2** | SSD | 16,000 (3 IOPS per GiB, bursts) | 250 MiB/s | Legacy; migrate to gp3 for lower cost |
| **io2 Block Express** | SSD | 256,000 | 4,000 MiB/s | Critical, latency-sensitive databases (SAP HANA, Oracle, SQL Server); 99.999% durability |
| **io1** | SSD | 64,000 | 1,000 MiB/s | Older provisioned-IOPS workloads |
| **st1** | HDD | 500 | 500 MiB/s | Big, sequential reads and writes: log processing, data warehouses, Kafka |
| **sc1** | HDD | 250 | 250 MiB/s | Cold, rarely accessed data at the lowest EBS price |

Sizes go up to 16 TiB for most types and **64 TiB** for gp3 and io2. HDD volumes cannot be boot
volumes.

:::exam
**gp3 decouples performance from size**: you pay for capacity, and separately for any IOPS or
throughput above the included 3,000 IOPS and 125 MiB/s. With gp2 you had to over-provision
storage to get IOPS. "Need 10,000 IOPS on a 200 GiB volume at the lowest cost" → **gp3** with
10,000 provisioned IOPS. "Sub-millisecond latency, more than 80,000 IOPS, highest durability" →
**io2 Block Express**. "Large sequential throughput, cheapest" → **st1**.
:::

**Elastic Volumes** let you increase size, change type and adjust IOPS and throughput on a
**live** volume — no detach, no downtime (you still extend the file system inside the OS).

**Multi-Attach** (io1 and io2) attaches one volume to up to 16 Nitro instances **in the same
AZ**; the application must handle concurrent writes with a cluster-aware file system. For shared
files across AZs, use EFS or FSx instead.

Instance performance matters too: every instance type has a maximum EBS bandwidth and IOPS. A
256,000-IOPS volume on a small instance is limited by the instance.

## Instance store

**Instance store** volumes are NVMe disks physically attached to the host. They are very fast
and included in the instance price, but **ephemeral**: data is lost when the instance stops,
hibernates or terminates, or its disk fails. Use them for caches, buffers, scratch data, and for
replicated data (Cassandra, Kafka, HDFS) where other nodes hold copies.

```question
id: blk-instance-store-cache
prompt: >-
  A video analytics application needs a 4 TB temporary working area with the highest possible
  random I/O performance. The data is rebuilt from S3 if lost. Which storage is MOST cost-effective?
choices:
  - text: The NVMe instance store of a storage optimized instance
    correct: true
  - text: An io2 Block Express volume with 200,000 IOPS
    why: It performs well but costs much more for data that is disposable.
  - text: Amazon EFS with Elastic throughput
    why: A network file system adds latency and cost.
  - text: An st1 volume
    why: HDDs are poor at random I/O.
explanation: Instance store is the fastest, and its cost is included in the instance price — ideal for rebuildable data.
```

## Snapshots

**Snapshots** are point-in-time, **incremental** backups of a volume, stored in a regional,
S3-backed store (not in your buckets). They are how block data moves:

- **Another AZ**: create a volume from the snapshot in any AZ of the Region.
- **Another Region**: copy the snapshot (for disaster recovery or migration).
- **Another account**: share the snapshot (with a customer managed KMS key if it is encrypted).

Managing them:

- **Amazon Data Lifecycle Manager (DLM)** creates, retains and deletes snapshots (and EBS-backed
  AMIs) on a schedule, by tag, including cross-Region copies. **AWS Backup** does the same across
  many services.
- **Fast Snapshot Restore** removes the latency of first access to blocks of a volume created
  from a snapshot (which are otherwise loaded lazily from storage) — for volumes that must perform
  fully at once.
- **EBS Snapshots Archive** stores rarely needed snapshots for up to 75% less, with a restore that
  takes 24 to 72 hours and a 90-day minimum.
- **Recycle Bin** keeps deleted snapshots and AMIs for a retention period, so accidental
  deletions can be undone.

## Encryption

EBS encryption uses **AWS KMS** keys and encrypts data at rest, data moving between the instance
and the volume, snapshots, and volumes created from them, with no noticeable performance impact.
Turn on **encryption by default** per Region so every new volume is encrypted.

An existing unencrypted volume cannot be encrypted in place: **snapshot → copy the snapshot with
encryption enabled → create a volume from the copy** (or launch from an encrypted AMI copy).

```card
id: c-blk-encrypt-existing
front: How do you encrypt an existing unencrypted EBS volume?
back: Create a snapshot, copy it with encryption enabled (choosing a KMS key), create a new volume from the encrypted copy, and swap it in.
```

```question
id: blk-dr-region
domain: resilient
prompt: >-
  A company must be able to restore its EC2 instances' EBS data in another Region after a regional
  outage, with daily recovery points kept for 14 days, and with the LEAST operational effort. What
  should it use?
choices:
  - text: Amazon Data Lifecycle Manager (or AWS Backup) policies that snapshot daily and copy the snapshots to the other Region
    correct: true
  - text: EBS Multi-Attach to instances in the other Region
    why: Multi-Attach works only within one AZ.
  - text: A cron job on each instance that runs the AWS CLI to create snapshots
    why: Works, but is custom code to maintain on every instance.
  - text: RAID 1 across two EBS volumes
    why: Both volumes are in the same AZ.
explanation: DLM and AWS Backup automate snapshot schedules, retention and cross-Region copies.
```

```reflect
prompt: A team runs PostgreSQL on EC2 with a 2 TiB gp2 volume because "we needed 6,000 IOPS". What would you change, and what would they gain?
answer: >-
  Move to gp3 with Elastic Volumes, without downtime: 2 TiB of gp3 includes 3,000 IOPS, so
  provision 6,000 IOPS (and more throughput if needed) explicitly. They could even shrink to the
  capacity they actually use by migrating data to a smaller volume, since gp3 performance no
  longer depends on size. gp3 also costs less per GiB than gp2.
```
