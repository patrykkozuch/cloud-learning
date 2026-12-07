---
title: S3 performance, replication and events
minutes: 25
objectives:
  - Scale request rates with prefixes, and speed up transfers with multipart upload, byte-range fetches and Transfer Acceleration
  - Configure Cross-Region and Same-Region Replication, and know what is and is not replicated
  - React to new objects with event notifications and EventBridge
  - Use static website hosting, Requester Pays, Batch Operations and Storage Lens appropriately
key_points:
  - Each prefix supports at least 3,500 writes and 5,500 reads per second; spread hot keys over more prefixes to scale further
  - Multipart upload is recommended above about 100 MB and required above 5 GB; abort incomplete uploads with a lifecycle rule
  - Transfer Acceleration routes uploads from far-away clients through CloudFront edge locations onto the AWS backbone
  - Replication needs versioning on both buckets and an IAM role; it copies new objects asynchronously — use Batch Replication for existing ones
  - Delete markers are replicated only if you enable it, and deletions of specific versions are never replicated
  - S3 Replication Time Control replicates 99.99% of objects within 15 minutes, with metrics and notifications
  - Event notifications go to SQS, SNS, Lambda or EventBridge; EventBridge adds rich filtering and many targets
pretest: [s3-prefix-perf, s3-crr-existing]
labs: [s3-replication]
---

S3 scales without you provisioning anything, but how you name keys, upload data and copy it
between buckets still decides performance, cost and resilience.

## Request performance

S3 automatically partitions a bucket as load grows. Each **prefix** (the part of the key before
the object name, such as `logs/2026/06/`) supports at least **3,500 `PUT`/`COPY`/`POST`/`DELETE`
and 5,500 `GET`/`HEAD` requests per second**, and there is no limit on the number of prefixes. To
read at 55,000 requests per second, spread the objects over ten prefixes. When S3 is still
scaling up it may answer **503 Slow Down**; retry with exponential backoff.

| Technique | Helps with |
|---|---|
| **Multipart upload** | Large uploads: parts go in parallel, a failed part is retried alone, and uploads can be paused and resumed |
| **Byte-range fetches** | Large downloads in parallel parts, or reading only the header of a file |
| **S3 Transfer Acceleration** | Uploads from clients far from the bucket's Region, over the public internet: data enters the AWS network at the nearest edge location |
| **CloudFront** | Read-heavy, global content: cached at the edge, fewer requests reach S3 |
| **S3 Express One Zone** | Consistent single-digit-millisecond access next to compute in one AZ |

Incomplete multipart uploads keep their parts — and their storage charges — until you finish or
abort them; add a lifecycle rule that aborts them after a few days.

```question
id: s3-transfer-acceleration
prompt: >-
  Field teams on several continents upload 2 GB video files to a bucket in us-east-1 over the
  internet. Uploads are slow and often fail part way. Which TWO changes help MOST? (Choose TWO.)
type: multi
choices:
  - text: Use multipart upload so parts upload in parallel and failed parts are retried alone
    correct: true
  - text: Enable S3 Transfer Acceleration and upload through the accelerate endpoint
    correct: true
  - text: Move the bucket to S3 One Zone-IA
    why: Storage class does not change upload speed.
  - text: Enable versioning on the bucket
    why: Versioning keeps old versions; it does not speed uploads.
  - text: Put the bucket behind a Network Load Balancer
    why: S3 is not a load balancer target.
explanation: Multipart upload makes large uploads parallel and resumable; Transfer Acceleration carries them over the AWS backbone from the nearest edge location.
```

## Replication

S3 can copy objects automatically to another bucket:

- **Cross-Region Replication (CRR)** — to another Region: disaster recovery, compliance copies
  far away, lower latency for users in another Region.
- **Same-Region Replication (SRR)** — within a Region: aggregate logs from many buckets, keep a
  live copy in another account, copy production data to a test account.

Requirements and behaviour worth memorising:

- **Versioning** must be enabled on **both** buckets, and S3 needs an **IAM role** that can read
  the source and replicate into the destination. The buckets can be in different accounts.
- Replication is **asynchronous** and applies to objects written **after** the rule exists. To
  copy existing objects, or retry failed ones, use **S3 Batch Replication**.
- **Delete markers** are replicated only if you turn on delete marker replication.
  **Deletes of specific versions are never replicated**, so a malicious or mistaken permanent
  delete in the source does not destroy the copy.
- You can change the **storage class** of replicas (for example to Standard-IA or Glacier in the
  DR Region) and make the destination account the **owner** of replicas.
- Objects encrypted with SSE-KMS replicate when you allow it in the rule and give the role
  access to the keys on both sides.
- **S3 Replication Time Control (RTC)** adds an SLA — 99.99% of objects replicated within
  **15 minutes** — with replication metrics and events for late objects.
- Replication is one-way per rule. For active-active use, configure **two-way replication** with
  **replica modification sync**, typically behind a **Multi-Region Access Point**.

```mermaid
flowchart LR
  app[Application] --> src[("Bucket in eu-central-1<br/>versioned")]
  src -- "replication rule + IAM role" --> dst[("Bucket in eu-west-1<br/>versioned, Standard-IA")]
  src -. "existing objects" .-> batch[S3 Batch Replication] -.-> dst
```

```card
id: c-s3-replication-reqs
front: What does S3 replication require, and what does it copy by default?
back: Versioning on source and destination, plus an IAM role for S3. By default it copies new objects only, asynchronously — not existing objects, not delete markers, never version deletions.
```

## Event-driven S3

**Event notifications** fire when objects are created, deleted, restored or replicated, and can
target **SQS**, **SNS** or **Lambda** directly, with prefix and suffix filters (for example,
only `uploads/*.jpg`). Sending events to **Amazon EventBridge** instead lets you match on any
event field, route one event to many targets, and archive and replay events. A classic pattern:
an upload triggers a Lambda function that creates thumbnails — writing them under a *different*
prefix, or the function triggers itself forever.

## Other features that appear in questions

- **Static website hosting** serves objects as a website over HTTP from a website endpoint. For
  HTTPS, a custom domain and a private bucket, put **CloudFront** with OAC in front instead.
- **Requester Pays** makes the requester pay for requests and data transfer when they download
  from your bucket — useful for sharing large datasets.
- **S3 Batch Operations** runs one action across billions of objects listed in a manifest or S3
  Inventory: copy, re-encrypt, tag, restore from Glacier, invoke Lambda.
- **S3 Storage Lens** shows usage and activity across accounts and Regions, with recommendations
  (for example, buckets without lifecycle rules or with many incomplete uploads).

```question
id: s3-event-thumbnails
prompt: >-
  Every image uploaded to `uploads/` must be resized within seconds, and the solution should
  require the LEAST operational overhead. What should the solutions architect design?
choices:
  - text: An S3 event notification for `uploads/` that invokes a Lambda function, which writes thumbnails under `thumbnails/`
    correct: true
  - text: A cron job on EC2 that lists the bucket every minute
    why: Polling adds latency, cost and a server to manage.
  - text: An S3 lifecycle rule that resizes images
    why: Lifecycle rules transition or expire objects; they do not process them.
  - text: S3 Replication to a second bucket that resizes images
    why: Replication copies objects unchanged.
explanation: Event notifications push each upload to Lambda; writing results to another prefix avoids triggering the function again.
```

```reflect
prompt: A ransomware attacker gains write access to the source bucket and permanently deletes object versions. Explain how a replication setup can still protect the data, and which settings matter.
answer: Permanent deletes of specific versions are never replicated, so the replicas survive. Putting the destination bucket in a separate account (with owner override) keeps it out of reach of the compromised credentials, and Object Lock on the destination stops anyone deleting the replicas during the retention period. Delete marker replication should be considered carefully — it only hides objects, but it is safer to leave it off if the copy is meant as a backup.
```
