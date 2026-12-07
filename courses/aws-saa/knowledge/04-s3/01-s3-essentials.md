---
title: S3 essentials
minutes: 15
objectives:
  - Describe buckets, objects and keys
  - Choose a storage class from an access pattern
  - Explain what versioning protects against
key_points:
  - S3 is designed for 99.999999999% (11 nines) durability by storing data across multiple Availability Zones — except the One Zone classes
  - New objects are encrypted at rest by default with SSE-S3; use SSE-KMS when you need key policies and an audit trail of key use
  - With versioning, a delete only adds a delete marker; earlier versions stay until you delete them by version ID
  - Lifecycle rules move objects to cheaper classes or expire them automatically
pretest: [s3-versioning-delete, s3-rare-access]
labs: [s3-cli-basics]
---

Amazon S3 stores **objects** (data plus metadata) in **buckets**. A bucket lives in one
Region, but its name is unique across all of AWS. Inside a bucket, an object is identified by
its **key** — `reports/2026/june.csv` is a single key; the "folders" are just a naming convention.

## Storage classes

Pick the class from how often the data is read and how fast it must come back:

| Class | Access pattern | Retrieval | Availability Zones |
|---|---|---|---|
| S3 Standard | Frequent | Milliseconds | ≥ 3 |
| S3 Intelligent-Tiering | Unknown or changing | Milliseconds (archive tiers optional) | ≥ 3 |
| S3 Standard-IA | Infrequent (about monthly) | Milliseconds, per-GB retrieval fee | ≥ 3 |
| S3 One Zone-IA | Infrequent, re-creatable data | Milliseconds | **1** |
| S3 Glacier Instant Retrieval | Rare (about quarterly) | Milliseconds | ≥ 3 |
| S3 Glacier Flexible Retrieval | Archive | Minutes to hours | ≥ 3 |
| S3 Glacier Deep Archive | Long-term archive | Within 12–48 hours | ≥ 3 |

:::exam Exam tip
Words like *rarely accessed* but *needed immediately* point to Glacier Instant Retrieval or
Standard-IA; *can be re-created* allows One Zone-IA; *unpredictable access* suggests Intelligent-Tiering.
:::

## Lifecycle rules

```mermaid
flowchart LR
  put[New object] --> std[S3 Standard]
  std -- after 30 days --> ia[S3 Standard-IA]
  ia -- after 90 days --> gfr[Glacier Flexible Retrieval]
  gfr -- after 365 days --> exp[Expire]
```

Objects must stay at least 30 days in their current class before a lifecycle rule can move
them to Standard-IA or One Zone-IA.

## Protecting data

- **Versioning** keeps every version of an object. Overwrites create new versions; deletes add a
  *delete marker*. Combine it with lifecycle rules to expire old versions.
- **Encryption**: SSE-S3 is on by default. SSE-KMS adds key policies and CloudTrail records of
  every use of the key. SSE-C uses keys you supply with each request.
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

```reflect
prompt: When would you choose SSE-KMS over the default SSE-S3 encryption?
answer: When you need control over the key (key policies, separation of duties, disabling the key) or an audit trail of every use of the key in CloudTrail — at the cost of KMS request charges and quotas.
```
