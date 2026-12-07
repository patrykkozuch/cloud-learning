---
title: Securing S3
minutes: 25
objectives:
  - Keep buckets private with Block Public Access, Object Ownership and bucket policies
  - Share data safely with access points, presigned URLs and organization-wide conditions
  - Choose between SSE-S3, SSE-KMS, DSSE-KMS, SSE-C and client-side encryption, and enforce TLS
  - Protect objects from deletion with Object Lock, legal holds and MFA Delete
  - Audit access with server access logs, CloudTrail data events, Macie and Access Analyzer
key_points:
  - Block Public Access overrides any policy or ACL that would make data public; it is on by default for new buckets and can be set for the whole account
  - Object Ownership set to bucket owner enforced disables ACLs, so only policies control access
  - "Deny requests where aws:SecureTransport is false to enforce TLS; deny requests not from a VPC endpoint with aws:SourceVpce to keep traffic private"
  - SSE-KMS with S3 Bucket Keys cuts KMS request costs; customer managed keys add key policies, rotation and audit
  - SSE-C is disabled by default on new buckets; encrypt client-side when the data must be encrypted before it leaves your systems
  - Object Lock (WORM) needs versioning. Compliance mode cannot be shortened or removed by anyone; governance mode can be overridden with a special permission
  - Presigned URLs grant time-limited access to one object using the signer's permissions
pretest: [s3-bpa-override, s3-enforce-tls]
labs: [s3-data-protection]
---

S3 makes sharing easy, which is why most real-world data leaks involve a bucket. The exam tests
the layers that keep data private, encrypted and undeletable when it must be.

## Keeping buckets private

Three settings do most of the work:

1. **Block Public Access (BPA)** — four switches (block public ACLs, ignore public ACLs, block
   public bucket policies, restrict public buckets) at the **account** or bucket level. When on,
   they override any ACL or policy that would make data public. New buckets have them on.
2. **Object Ownership: bucket owner enforced** — the default for new buckets. ACLs are disabled
   and the bucket owner owns every object, even ones uploaded by other accounts. Access is then
   controlled by policies alone.
3. **Bucket policies** — resource-based policies for who may do what, under which conditions.

Useful bucket policy conditions:

| Goal | Condition |
|---|---|
| Only TLS connections | Deny when `aws:SecureTransport` is `false` |
| Only through our VPC endpoint | Deny when `aws:SourceVpce` is not the endpoint ID |
| Only our organization | Allow with `aws:PrincipalOrgID` |
| Only CloudFront | Allow the `cloudfront.amazonaws.com` service principal when `aws:SourceArn` is the distribution |
| Only a specific KMS key | Deny `s3:PutObject` when `s3:x-amz-server-side-encryption-aws-kms-key-id` is another key |

A policy that enforces TLS for every request:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "DenyInsecureTransport",
    "Effect": "Deny",
    "Principal": "*",
    "Action": "s3:*",
    "Resource": ["arn:aws:s3:::acme-records", "arn:aws:s3:::acme-records/*"],
    "Condition": {"Bool": {"aws:SecureTransport": "false"}}
  }]
}
```

Note the two resources: bucket-level actions (`ListBucket`) apply to the bucket ARN,
object-level actions (`GetObject`) to `bucket/*`.

```question
id: s3-cloudfront-only
prompt: >-
  A static website is served from a private S3 bucket through a CloudFront distribution. Users
  must not be able to bypass CloudFront and read objects from S3 directly. What should the
  solutions architect configure?
choices:
  - text: Origin access control (OAC) on the distribution, and a bucket policy that allows the CloudFront service principal only for that distribution's ARN
    correct: true
  - text: Make the bucket public and restrict access with a referer header check
    why: Referer headers are trivial to forge and the bucket would be public.
  - text: S3 static website hosting with Block Public Access disabled
    why: The website endpoint requires public objects.
  - text: A presigned URL for every object, embedded in the HTML
    why: Expiring URLs in static HTML break, and they bypass CloudFront anyway.
explanation: OAC signs CloudFront's requests to S3. The bucket policy allows `cloudfront.amazonaws.com` with `aws:SourceArn` equal to the distribution, so direct requests are denied.
```

## Sharing without opening up

- **Presigned URLs** grant time-limited access to a single object (download or upload) using the
  permissions of whoever signed them. The URL expires — at most 7 days, and never later than the
  signer's credentials. Typical use: let a browser upload straight to S3 without proxying the file.
- **S3 Access Points** give each application or team its own hostname and **access point
  policy** on a shared bucket, instead of one huge bucket policy. An access point can be
  restricted to a **VPC** so it is unreachable from the internet.
- **Multi-Region Access Points** give one global endpoint in front of buckets in several
  Regions, routing to the closest copy and failing over between them.
- **CORS** rules let browser code from another domain call the bucket; they are not an access
  control on their own.

## Encryption

Every object is encrypted at rest. You choose who manages the key:

| Option | Key managed by | Choose it when |
|---|---|---|
| **SSE-S3** (default) | S3 (AES-256) | You just need encryption at rest |
| **SSE-KMS** | AWS KMS — the AWS managed key `aws/s3` or a **customer managed key** | You need key policies, separation of duties, the ability to disable the key, and CloudTrail logs of key use |
| **DSSE-KMS** | KMS, applied in two independent layers | Compliance rules demand dual-layer encryption |
| **SSE-C** | You, sent with every request | Rare; **disabled by default on new buckets** since April 2026 |
| **Client-side** | You, before upload | Data must be encrypted before it leaves your systems; S3 never sees plaintext |

**S3 Bucket Keys** make S3 generate a short-lived bucket-level key from your KMS key, cutting
KMS requests (and their cost and throttling) by up to 99%. Turn them on whenever you use SSE-KMS
at scale.

Encryption **in transit** uses TLS (HTTPS). Enforce it with the `aws:SecureTransport` policy
above. Default encryption applies to new objects only; to re-encrypt existing objects with a new
key, copy them in place, for example with **S3 Batch Operations**.

```card
id: c-s3-bucket-keys
front: What do S3 Bucket Keys do?
back: S3 derives a bucket-level data key from your KMS key, reducing KMS API calls — and their cost and throttling risk — by up to 99% for SSE-KMS.
```

## Making data undeletable

- **Object Lock** stores object versions as **write once, read many (WORM)**. It requires
  versioning and is usually enabled when the bucket is created (you can enable it on existing
  buckets too). Each version can have:
  - a **retention period** in **governance mode** — users with `s3:BypassGovernanceRetention`
    can still delete or shorten it — or **compliance mode** — **nobody, including the root user,**
    can delete the version or shorten the period until it ends;
  - a **legal hold** — no expiry; protects the version until someone with
    `s3:PutObjectLegalHold` removes the hold.
  A bucket can have **default retention** applied to every new object.
- **MFA Delete** requires the root user's MFA code to permanently delete a version or change the
  bucket's versioning state. Only the root user can enable it, through the CLI or API.
- **Replication to another account** (next lesson) keeps a copy out of reach of anyone who
  compromises the source account.

:::exam Exam tip
*"Must not be deleted or modified by anyone, including administrators, for N years"* →
**Object Lock in compliance mode**. *"Most users cannot delete, but a few administrators may
override"* → **governance mode**. *"Keep until the lawsuit ends, no fixed date"* → **legal hold**.
:::

## Seeing who did what

| Tool | What it gives you |
|---|---|
| **CloudTrail management events** | Bucket-level API calls (create bucket, change policy) — on by default |
| **CloudTrail data events** | Object-level calls (`GetObject`, `PutObject`) — opt-in, charged per event |
| **Server access logs** | Detailed request records delivered to another bucket, best effort, no extra charge beyond storage |
| **Amazon Macie** | Discovers sensitive data (PII, credentials) and reports buckets that are public, unencrypted or shared |
| **IAM Access Analyzer for S3** | Lists buckets shared publicly or with other accounts |
| **S3 Inventory** | Scheduled CSV/Parquet listing of objects with encryption and replication status |

```question
id: s3-macie
prompt: >-
  A company must find every S3 object across 50 accounts that contains credit card numbers or
  passport numbers, with the LEAST custom development. Which service should it use?
choices:
  - text: Amazon Macie
    correct: true
  - text: Amazon GuardDuty
    why: Detects threats such as unusual access to S3; it doesn't inspect what objects contain.
  - text: AWS Config
    why: Records bucket settings, not what objects contain.
  - text: Amazon Inspector
    why: Finds software vulnerabilities in compute resources, not data in S3.
explanation: Macie uses machine learning and pattern matching to discover sensitive data in S3, organization-wide through a delegated administrator.
```

```reflect
prompt: A bucket holds financial records. Explain how Block Public Access, a bucket policy, SSE-KMS and Object Lock each protect it against a different threat.
answer: Block Public Access stops anyone from accidentally making the data public with a policy or ACL. The bucket policy limits who can reach it and how — only certain principals, only over TLS, perhaps only through a VPC endpoint. SSE-KMS keeps the data unreadable without permission to use the key, and logs every use of the key. Object Lock stops deletion or overwriting — by mistake, by ransomware or by a compromised administrator — for the retention period.
```
