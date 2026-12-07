---
title: S3 essentials
minutes: 25
objectives:
  - Describe buckets, objects, keys and the S3 consistency model
  - Choose a storage class from an access pattern, including minimum durations and retrieval fees
  - Automate transitions and expiration with lifecycle rules
  - Explain what versioning protects against
key_points:
  - S3 is designed for 99.999999999% (11 nines) durability by storing data across multiple Availability Zones — except the One Zone classes
  - S3 is strongly consistent — a read after a successful write or delete returns the latest state
  - Objects can be up to 5 TB; a single PUT is limited to 5 GB, so larger objects need multipart upload
  - Infrequent-access classes charge per GB retrieved and have minimum storage durations (30 days for IA, 90 for Glacier Instant and Flexible, 180 for Deep Archive)
  - Intelligent-Tiering moves objects between tiers automatically for a small monitoring fee — the answer for unknown or changing access patterns
  - New objects are encrypted at rest by default with SSE-S3; use SSE-KMS when you need key policies and an audit trail of key use
  - With versioning, a delete only adds a delete marker; earlier versions stay until you delete them by version ID
  - Lifecycle rules move objects to cheaper classes or expire them automatically
pretest: [s3-versioning-delete, s3-rare-access]
labs: [s3-cli-basics]
---

Amazon S3 stores **objects** (data plus metadata) in **buckets**. A bucket lives in one
Region, but its name is unique across all of AWS. Inside a bucket, an object is identified by
its **key** — `reports/2026/june.csv` is a single key; the "folders" are just a naming convention.

## The basics that shape designs

- **Durability and availability.** S3 Standard is designed for 11 nines of durability and
  99.99% availability, storing data redundantly across at least three AZs.
- **Strong consistency.** After a successful `PUT` or `DELETE`, every subsequent read or list
  returns the new state — no stale reads to design around.
- **Size limits.** An object can be up to **5 TB**. A single `PUT` uploads at most **5 GB**, so
  anything larger needs **multipart upload** (recommended from about 100 MB).
- **Pay for what you store and do.** Storage per GB-month, requests, retrievals (for the
  infrequent-access classes) and data transfer out to the internet. Data transfer *in* is free.
- **Flat namespace, unlimited capacity.** No volume to size or grow.

## Storage classes

Pick the class from how often the data is read and how fast it must come back:

| Class | Access pattern | Retrieval | Availability Zones | Minimum duration |
|---|---|---|---|---|
| S3 Standard | Frequent | Milliseconds | ≥ 3 | — |
| S3 Intelligent-Tiering | Unknown or changing | Milliseconds (archive tiers optional) | ≥ 3 | — |
| S3 Express One Zone | Very frequent, latency-critical | Single-digit milliseconds | **1** (you choose it) | — |
| S3 Standard-IA | Infrequent (about monthly) | Milliseconds, per-GB retrieval fee | ≥ 3 | 30 days |
| S3 One Zone-IA | Infrequent, re-creatable data | Milliseconds, per-GB retrieval fee | **1** | 30 days |
| S3 Glacier Instant Retrieval | Rare (about quarterly) | Milliseconds, higher retrieval fee | ≥ 3 | 90 days |
| S3 Glacier Flexible Retrieval | Archive | Minutes to hours | ≥ 3 | 90 days |
| S3 Glacier Deep Archive | Long-term archive | Within 12–48 hours | ≥ 3 | 180 days |

A few details decide exam answers:

- **Glacier Flexible Retrieval** offers expedited (1–5 minutes), standard (3–5 hours) and free
  bulk (5–12 hours) retrievals. **Deep Archive** offers standard (within 12 hours) and bulk
  (within 48 hours). Archived objects must be **restored** before you can read them.
- The IA classes and Glacier Instant Retrieval bill a **minimum object size of 128 KB**, and
  every class with a minimum duration charges for the full period even if you delete early.
  Millions of tiny or short-lived objects belong in Standard.
- **Intelligent-Tiering** moves each object between a frequent, an infrequent (after 30 days
  without access) and an archive instant access tier (after 90 days), with optional asynchronous
  archive tiers. It charges a small per-object monitoring fee but **no retrieval fees**; objects
  under 128 KB stay in the frequent tier and are not monitored.
- **S3 Express One Zone** uses *directory buckets* in an AZ you choose, for consistently low
  latency next to your compute (machine-learning training, interactive analytics). It trades
  multi-AZ resilience for speed.

:::exam Exam tip
Words like *rarely accessed* but *needed immediately* point to Glacier Instant Retrieval or
Standard-IA; *can be re-created* allows One Zone-IA; *unpredictable access* suggests
Intelligent-Tiering; *retrieval within 12 hours is fine, cheapest possible* means Deep Archive.
:::

:::note Amazon Glacier versus the S3 Glacier storage classes
The original, vault-based **Amazon Glacier** service no longer accepts new customers. The
**S3 Glacier storage classes** above are part of S3 and are what you use — and what the exam
means by archival storage in S3.
:::

## Lifecycle rules

```mermaid
flowchart LR
  put[New object] --> std[S3 Standard]
  std -- after 30 days --> ia[S3 Standard-IA]
  ia -- after 90 days --> gfr[Glacier Flexible Retrieval]
  gfr -- after 365 days --> exp[Expire]
```

A lifecycle configuration holds rules, each with a filter (prefix, tags, object size) and
actions:

- **Transition** current or noncurrent versions to another class after a number of days.
- **Expire** current versions (on a versioned bucket this adds a delete marker) or permanently
  delete noncurrent versions after a number of days.
- **Abort incomplete multipart uploads**, whose parts otherwise keep costing money.
- **Remove expired delete markers.**

Objects must stay at least 30 days in their current class before a lifecycle rule can move
them to Standard-IA or One Zone-IA, and by default lifecycle does not transition objects smaller
than 128 KB, which would cost more in the cheaper class.

## Versioning

**Versioning** keeps every version of an object. Overwrites create new versions; a `DELETE`
without a version ID only adds a **delete marker**, which hides the object. To restore the
object, delete the delete marker; to remove data for good, delete specific version IDs.
Versioning is a bucket setting with three states — unversioned, **enabled**, **suspended** —
and once enabled it can be suspended but never turned off. Combine it with lifecycle rules that
expire noncurrent versions, or the bucket grows forever.

## Protecting data

- **Encryption**: SSE-S3 is on by default. SSE-KMS adds key policies and CloudTrail records of
  every use of the key. The S3 security lesson covers the options in depth.
- **Object Lock** stores objects as write-once-read-many (WORM) for a retention period.
- **Block Public Access** is enabled on new buckets; serve public content through CloudFront
  with origin access control instead of opening the bucket.

```question
id: s3-one-zone
prompt: Thumbnails can be regenerated from the originals at any time and are read about once a month. Which class is the MOST cost-effective?
choices:
  - text: S3 One Zone-IA
    correct: true
    why: Infrequent access, and losing an AZ is acceptable because the data can be re-created.
  - text: S3 Standard
    why: Works, but you pay for frequent-access storage you do not need.
  - text: S3 Glacier Deep Archive
    why: Retrieval takes hours, too slow for thumbnails.
  - text: S3 Intelligent-Tiering
    why: Useful for unknown patterns; here the pattern is known and the data is re-creatable.
domain: cost
explanation: One Zone-IA is the cheapest millisecond-access class, at the price of single-AZ storage.
```

```card
front: What does a DELETE without a version ID do in a versioned bucket?
back: It adds a delete marker. Earlier versions remain and can be restored by deleting the marker.
```

```question
id: s3-small-objects
domain: cost
prompt: >-
  An application stores 50 million objects of about 8 KB each. Most are read a few times in the
  first week and then rarely. A colleague proposes a lifecycle rule to Standard-IA after 30 days.
  What is the main problem?
choices:
  - text: Standard-IA bills each object as at least 128 KB, so the tiny objects would cost more, not less
    correct: true
  - text: Lifecycle rules cannot transition objects to Standard-IA
    why: They can, after 30 days.
  - text: Standard-IA does not offer millisecond retrieval
    why: It does; it charges per GB retrieved.
  - text: Objects in Standard-IA are stored in a single AZ
    why: That is One Zone-IA.
explanation: Small objects are a poor fit for the IA classes because of the 128 KB minimum billable size (lifecycle skips objects under 128 KB by default for this reason).
```

```reflect
prompt: When would you choose SSE-KMS over the default SSE-S3 encryption?
answer: When you need control over the key (key policies, separation of duties, disabling the key) or an audit trail of every use of the key in CloudTrail — at the cost of KMS request charges and quotas.
```
