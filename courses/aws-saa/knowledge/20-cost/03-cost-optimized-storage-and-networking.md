---
title: Cost-optimized storage and networking
minutes: 35
objectives:
  - Pick S3 storage classes and lifecycle rules from access patterns, retrieval needs and minimum durations
  - Remove hidden storage costs such as old versions, failed uploads, unattached volumes and old snapshots
  - Lower block and file storage costs with gp3, snapshot archiving and EFS lifecycle management
  - Design networks that avoid unnecessary data transfer, NAT gateway and public IP charges
key_points:
  - Choose the S3 class from how often and how fast data is read; mind minimum storage durations, minimum object sizes and retrieval fees
  - Lifecycle rules move and expire objects, old versions and incomplete multipart uploads; Intelligent-Tiering handles unknown patterns
  - gp3 is cheaper than gp2 for the same performance; archive rarely needed snapshots; EFS lifecycle moves cold files to Infrequent Access and Archive
  - Data in from the internet is free; data out, between AZs and between Regions is charged
  - Gateway endpoints for S3 and DynamoDB are free and avoid NAT gateway processing charges; CloudFront reduces internet egress and origin load
pretest: [s3-class-selection, nat-gateway-endpoint-cost]
labs: [s3-lifecycle-costs]
---

## S3: match the class to the access pattern

| Access pattern | Class | Watch out for |
|---|---|---|
| Frequent, or unknown and short-lived | **Standard** | Highest storage price, no retrieval fee |
| Unknown or changing, long-lived | **Intelligent-Tiering** | Small monthly monitoring fee per object (objects under 128 KB aren't monitored); no retrieval fees |
| Monthly, needs milliseconds | **Standard-IA** | 30-day minimum, 128 KB minimum billable size, fee per GB retrieved |
| Monthly, re-creatable, one AZ is enough | **One Zone-IA** | Lost if the AZ is destroyed |
| Quarterly, needs milliseconds | **Glacier Instant Retrieval** | 90-day minimum, higher retrieval fee |
| Yearly, minutes to hours is fine | **Glacier Flexible Retrieval** | 90-day minimum; restores take minutes (expedited) to 12 hours (bulk) |
| Kept for compliance, hours to days is fine | **Glacier Deep Archive** | 180-day minimum; restores take up to 12 hours (48 for bulk) |

**Lifecycle rules** apply the plan automatically: transition objects as they age, expire them when
retention ends, delete **noncurrent versions** after N days (in versioned buckets, every overwrite
keeps a billed copy), and **abort incomplete multipart uploads** (their parts are billed but
invisible in listings). Lifecycle skips objects under 128 KB by default, and each transition has a
per-request fee: millions of tiny objects cost more to move than they save — combine them first.

**S3 Storage Lens** shows storage and activity across accounts and buckets, with
recommendations (for example, buckets without lifecycle rules or with many incomplete uploads);
**Storage Class Analysis** watches a bucket or prefix and tells you when objects become
infrequently accessed. **Requester Pays** buckets make the downloader pay for requests and data
transfer — useful for sharing large public datasets.

```question
id: s3-intelligent-tiering-unknown
prompt: >-
  A media company stores 2 PB of video clips of 50 MB to 2 GB. Some clips become popular again
  months after upload and must stream instantly, but nobody can predict which. The company wants
  to lower storage costs without retrieval fees or operational effort. Which storage class fits
  BEST?
choices:
  - text: S3 Intelligent-Tiering, without the optional archive tiers
    correct: true
  - text: S3 Standard-IA for all clips
    why: Popular clips would pay retrieval fees on every read, and new uploads are read often.
  - text: S3 Glacier Flexible Retrieval
    why: Clips would need a restore before they could stream.
  - text: S3 One Zone-IA
    why: Risks losing originals if an AZ fails, and has retrieval fees.
explanation: >-
  Intelligent-Tiering moves each object between frequent, infrequent and archive instant access
  tiers based on its own access, with millisecond access and no retrieval fees; the per-object
  monitoring fee is small for large objects.
```

## Block and file storage

- **EBS**: move **gp2** to **gp3** in place — about 20% cheaper per GB with 3,000 IOPS and
  125 MB/s included at any size, and IOPS and throughput adjustable separately. Use io2 only for
  sustained high IOPS, st1 or sc1 for large sequential or cold data. **Delete unattached volumes**
  (they keep billing) and old snapshots; **Data Lifecycle Manager** or AWS Backup keeps snapshot
  retention under control. **EBS Snapshots Archive** stores rarely needed snapshots for up to 75%
  less, with a 90-day minimum and restores that take 24–72 hours.
- **EFS**: **lifecycle management** moves files not read for a set time to **Infrequent Access**
  and **Archive**, and back on access if you choose; **One Zone** file systems cost less for data
  that doesn't need several AZs; **elastic throughput** bills for what you use instead of
  provisioning for peaks.
- **FSx**: choose HDD storage for large, throughput-oriented Windows file shares, and turn on data
  deduplication and compression where the file system supports them.
- **DynamoDB**: the **Standard-IA table class** cuts storage cost for tables that are mostly
  storage; **TTL** deletes expired items for free.
- **CloudWatch Logs**: set **retention** — log groups never expire by default.

## Data transfer and the network

```mermaid
flowchart LR
  internet((Internet)) -->|in: free| vpc
  vpc -->|out: per GB| internet
  subgraph region[Region]
    subgraph vpc[VPC]
      a[AZ a] <-->|per GB, each direction| b[AZ b]
      nat[NAT gateway<br/>per hour + per GB] 
      gw[Gateway endpoint<br/>free]
    end
    s3[(S3 / DynamoDB)]
  end
  gw --> s3
  nat -.->|same traffic, billed| s3
  vpc -->|per GB| other[Other Region]
  vpc -->|free from AWS origins| cf[CloudFront] -->|cheaper egress, cached| users((Users))
```

- **Into AWS** from the internet: free. **Out to the internet**: per GB (the first 100 GB a month
  are free across services). **Between AZs**: a small charge per GB in each direction.
  **Between Regions**: per GB. **Within one AZ over private IPs**: free.
- A **NAT gateway** bills per hour and **per GB processed**. Private instances that pull large
  amounts of data from S3 or DynamoDB through it pay twice; a **gateway endpoint** for S3 or
  DynamoDB is free. **Interface endpoints** cost per hour and per GB, but much less per GB than a
  NAT gateway for traffic to supported services.
- **CloudFront** serves cached content close to users: transfer from AWS origins to CloudFront is
  free, and its egress pricing is lower than serving the same bytes from EC2 or S3 directly.
- **Direct Connect** has lower data transfer out rates than the internet for large, steady volumes.
- **Transit Gateway** charges per attachment hour and per GB processed; **VPC peering** has no
  hourly or processing charge, only the usual cross-AZ or cross-Region transfer.
- **Public IPv4 addresses** cost per hour each, attached or not: release unused Elastic IPs and
  prefer private addressing, load balancers or IPv6.
- Chatty components in **the same AZ** avoid cross-AZ charges — but resilience comes first: keep
  Multi-AZ for production, and accept the transfer cost.

```question
id: cloudfront-egress-savings
prompt: >-
  A company serves 400 TB a month of product images directly from an S3 bucket to customers around
  the world. Data transfer out is now its largest AWS cost, and customers far from us-east-1 see
  slow pages. What should a solutions architect do?
choices:
  - text: Put a CloudFront distribution with origin access control in front of the bucket
    correct: true
  - text: Move the bucket to S3 One Zone-IA
    why: Changes the storage price, not the transfer cost, and adds retrieval fees.
  - text: Turn on S3 Transfer Acceleration
    why: Speeds up long-distance transfers for an extra fee per GB; it doesn't cache or reduce egress costs.
  - text: Replicate the bucket to five Regions
    why: Adds storage and replication transfer costs, without caching.
explanation: >-
  Transfer from S3 to CloudFront is free, CloudFront egress is cheaper, and edge caching both
  serves repeated requests without going to the origin and makes pages faster.
```

:::exam
"Private subnet instances read lots of S3 data, NAT costs are high" → **gateway endpoint**.
"Unknown access pattern" → **Intelligent-Tiering**. "Rarely accessed but needs milliseconds" →
**Standard-IA** or **Glacier Instant Retrieval**. "Compliance archive, retrieval within 48 hours"
→ **Deep Archive**. "Global users, high egress" → **CloudFront**.
:::

```card
id: c-data-transfer-costs
front: Which data transfer is free, and which costs money?
back: Free — inbound from the internet, within an AZ over private IPs, from AWS origins to CloudFront, through gateway endpoints to S3 and DynamoDB. Charged — out to the internet, between AZs (each direction), between Regions, NAT gateway processing, Transit Gateway processing, and interface endpoint processing (cheaper than NAT).
```

```card
id: c-hidden-storage-costs
front: Which storage costs hide in a typical account?
back: Noncurrent S3 versions, parts of incomplete multipart uploads, unattached EBS volumes, old snapshots and AMIs, idle Elastic IPs and public IPv4 addresses, log groups that never expire, and EFS files that could be in Infrequent Access.
```

```reflect
prompt: >-
  A data platform's private subnets pull 30 TB a month from S3 through NAT gateways in three AZs,
  its Spark jobs shuffle data between AZs, and raw data older than a year is never read but must
  be kept for seven years. Which three changes would you make first, and what might you give up?
answer: >-
  Add an S3 gateway endpoint so S3 traffic stops going through the NAT gateways (no processing
  charge, no trade-off). Add lifecycle rules that move raw data to Glacier Deep Archive after a
  year and expire it after seven (you give up fast access, which nobody uses). Run each Spark job's
  cluster in a single AZ to avoid cross-AZ shuffle charges (you give up AZ resilience for a batch
  job, which can rerun elsewhere if the AZ fails).
```
