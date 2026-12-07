---
title: Encryption with AWS KMS and CloudHSM
minutes: 35
objectives:
  - Explain envelope encryption and how AWS services use KMS keys
  - Choose between AWS owned, AWS managed and customer managed keys
  - Control key use with key policies, IAM policies, grants and encryption context, including across accounts
  - Plan key rotation, deletion and multi-Region keys
  - Decide when CloudHSM or an external key store is required
key_points:
  - Services encrypt data with data keys, and KMS encrypts the data keys with a KMS key that never leaves KMS unencrypted
  - Customer managed keys give you the key policy, rotation, deletion and cross-account sharing; AWS managed keys can't be shared with other accounts
  - Every KMS key has a key policy; IAM policies work only when the key policy lets the account grant access
  - Automatic rotation keeps the same key ID and keeps old key material to decrypt older data
  - Multi-Region keys share key material across Regions for disaster recovery and global applications
  - CloudHSM gives you single-tenant HSMs whose keys only you can use
pretest: [kms-envelope, kms-audit-control]
labs: [secrets-and-config]
---

## Envelope encryption

AWS Key Management Service (KMS) creates and protects **KMS keys** in hardware security modules
(HSMs) that are validated under FIPS 140-3. A KMS key never leaves KMS unencrypted: you send data
to KMS, or ask KMS to work for you.

KMS can encrypt only up to 4 KB directly, so services use **envelope encryption**:

1. The service calls `GenerateDataKey`. KMS returns a new **data key** twice: in plaintext, and
   encrypted under your KMS key.
2. The service encrypts your data with the plaintext data key, locally and fast, then discards
   the plaintext key.
3. It stores the encrypted data key next to the encrypted data.
4. To read the data, it sends the encrypted data key to KMS (`Decrypt`) and uses the returned
   plaintext key to decrypt the data.

```mermaid
flowchart LR
  svc[Service, e.g. S3 or EBS] -->|GenerateDataKey| kms{{KMS key}}
  kms -->|plaintext + encrypted data key| svc
  svc -->|encrypts with plaintext key| data[(Encrypted data<br/>+ encrypted data key)]
```

Because the KMS key only ever encrypts small data keys, one key can protect petabytes. Every use
of a key is a KMS API call, recorded in **CloudTrail**: who decrypted what, and when.

## Types of KMS keys

| | AWS owned keys | AWS managed keys | Customer managed keys |
|---|---|---|---|
| Example | Default encryption of DynamoDB tables | `aws/s3`, `aws/ebs`, `aws/rds` | Keys you create, such as `alias/orders` |
| Visible in your account | No | Yes | Yes |
| Key policy | AWS's | Set by AWS, read-only | **Yours** |
| Rotation | By the service | Every year, automatically | Optional, configurable |
| Use from other accounts | No | **No** | Yes, through the key policy |
| Monthly fee | None | None | $1 per key |

Choose a **customer managed key** when you must control who can use the key, audit and limit it
separately, disable or delete it, rotate it on your schedule, or share encrypted data with
another account. Sharing an encrypted EBS snapshot, AMI or RDS snapshot with another account
requires a customer managed key: snapshots encrypted with an AWS managed key can't be shared.

Keys can be **symmetric** (one AES-256 key, the default, used by AWS services), **asymmetric**
(an RSA or elliptic-curve key pair, to encrypt or sign outside AWS with the public key) or
**HMAC** (to create and verify message authentication codes).

```card
id: c-kms-key-types
front: AWS owned, AWS managed or customer managed KMS key?
back: AWS owned — invisible, free, default for some services. AWS managed (aws/s3, aws/ebs...) — visible, free, rotated yearly, policy set by AWS, can't be used by other accounts. Customer managed — $1 a month; your key policy, rotation, disable and delete, grants and cross-account use.
```

## Controlling access to keys

- The **key policy** is the primary control: every key has exactly one, and no one can use the
  key unless it allows them. The default key policy allows the account itself (`root`), which
  lets **IAM policies** in the account grant access. Without that statement, IAM policies alone
  can't give anyone access to the key.
- **Grants** give a principal temporary, narrow permissions on a key, usually created by AWS
  services for you — for example, when EC2 attaches an encrypted EBS volume.
- **Cross-account use** needs both sides: the key policy in the key's account allows the other
  account (or a role in it), and an IAM policy in the other account allows its role to use the
  key.
- **Condition keys** narrow use: `kms:ViaService` allows decryption only through a service such as
  S3 or Secrets Manager; `kms:CallerAccount` limits the accounts.
- **Encryption context** is a set of non-secret key-value pairs, such as
  `{"tenant": "acme"}`, bound to the ciphertext. Decryption fails unless the same context is
  provided, it appears in CloudTrail, and policies can require it.

```question
id: kms-snapshot-share
prompt: >-
  A company wants to share encrypted EBS snapshots with its disaster recovery account. The
  snapshots are encrypted with the AWS managed key aws/ebs, and sharing fails. What should the
  solutions architect do?
choices:
  - text: Copy the snapshots, encrypting the copies with a customer managed key whose key policy allows the DR account, and share the copies
    correct: true
  - text: Add the DR account to the key policy of aws/ebs
    why: The key policies of AWS managed keys can't be changed.
  - text: Share the snapshots unencrypted
    why: Removes protection, and an encrypted snapshot can't be copied to an unencrypted one.
  - text: Export the aws/ebs key material and import it in the DR account
    why: KMS key material can't be exported.
explanation: >-
  Only customer managed keys can be used across accounts. The DR account also needs an IAM policy
  that allows its role to use the key when it copies or restores the snapshots.
```

## Rotation and deletion

- **Automatic rotation** of a customer managed symmetric key creates new key material every
  365 days by default, or on a period you choose from 90 to 2,560 days; you can also rotate on
  demand. The key ID, ARN and policy don't change, and KMS keeps every older version of the key
  material, so older data still decrypts without re-encrypting anything. AWS managed keys rotate
  every year.
- Keys with **imported key material** (bring your own key) can only be rotated on demand, and
  asymmetric and HMAC keys are rotated by creating a new key and moving an alias to it.
- **Deleting** a key makes everything encrypted with it unreadable forever. KMS therefore waits
  7 to 30 days (30 by default) before deleting it, and you can cancel during that time. Disable a
  key first if you only need to stop its use.

:::exam
*"Rotate the encryption key every year, with the least effort"* → a customer managed key with
**automatic rotation** (or an AWS managed key). *"Rotate every 90 days"* → automatic rotation with
a 90-day period. *"Immediately stop all use of a key, reversibly"* → **disable** it.
:::

## Multi-Region keys

A **multi-Region key** is a set of keys in several Regions with the same key ID (it starts with
`mrk-`) and the same key material. Data encrypted in one Region can be decrypted in another
without calling across Regions, so it suits:

- **disaster recovery** — encrypted backups, snapshots or secrets copied to a recovery Region;
- **global applications** — DynamoDB global tables with client-side encryption, or signatures
  checked in many Regions.

Each replica is still a separate key with its own key policy, grants, aliases and $1 monthly fee.
A single-Region key can't be turned into a multi-Region key later.

## Performance and cost

KMS has request **quotas** per account and Region. A workload that reads and writes millions of
small SSE-KMS objects can be throttled and pays for every request. To reduce calls:

- **S3 Bucket Keys** let S3 use a short-lived bucket-level key for many objects, cutting the
  cost of KMS requests from S3 by up to 99%.
- The **AWS Encryption SDK** can cache data keys and reuse them for several messages.
- Request a quota increase when the traffic is legitimate.

```question
id: kms-throttling-bucket-key
domain: cost
prompt: >-
  An analytics pipeline writes tens of millions of small objects to an S3 bucket encrypted with
  SSE-KMS using a customer managed key. KMS costs are rising and some uploads fail with
  throttling errors. What should a solutions architect do?
choices:
  - text: Enable an S3 Bucket Key for the bucket's default encryption
    correct: true
  - text: Switch the bucket to the AWS managed key aws/s3
    why: Each object would still need its own KMS request.
  - text: Create a new KMS key every day
    why: Doesn't reduce the number of requests and adds key fees.
  - text: Use client-side encryption with a new data key for every object
    why: Still one KMS request per object.
explanation: >-
  A Bucket Key is generated from the KMS key and used to create data keys for many objects, so S3
  calls KMS far less often.
```

## CloudHSM and external keys

**AWS CloudHSM** provides dedicated, single-tenant HSMs (FIPS 140-3 Level 3) in a cluster in
your VPC. AWS manages the hardware, but **only you** manage the users and keys inside — AWS can't
use or recover them. Applications use standard interfaces (PKCS #11, JCE, OpenSSL). Spread HSMs
across Availability Zones for availability.

Use CloudHSM when a regulation requires single-tenant HSMs under your exclusive control, for
**SSL/TLS offload** from web servers, for **Oracle TDE**, or to protect the private keys of your
own certificate authority. A **CloudHSM key store** lets KMS keys live in your cluster, so AWS
services can still use them. An **external key store** goes further: the key stays in an HSM
outside AWS, and every use calls out to it.

| Requirement | Choose |
|---|---|
| Encrypt AWS resources with full audit and minimal effort | **KMS** customer managed key |
| You alone control single-tenant FIPS 140-3 Level 3 HSMs | **CloudHSM** |
| AWS services must use keys stored in your own CloudHSM cluster | KMS **CloudHSM key store** |
| Keys must never be stored at AWS | KMS **external key store** |

## Encryption at rest and in transit

| Service | At rest | To encrypt existing data |
|---|---|---|
| S3 | Always (SSE-S3 by default); choose SSE-KMS or DSSE-KMS for key control | Copy objects (S3 Batch Operations) |
| EBS | Turn on **encryption by default** per Region | Snapshot → encrypted copy → new volume |
| RDS and Aurora | Choose at creation; covers storage, backups, snapshots and replicas | Snapshot → encrypted copy → restore |
| DynamoDB | Always; AWS owned, AWS managed or customer managed key | Switch the table's key |
| EFS | Choose at creation | Create an encrypted file system and copy the data |

In transit, use **TLS** everywhere: certificates from ACM on load balancers and CloudFront, TLS
from clients to databases (enforced with settings such as `rds.force_ssl`), and bucket or queue
policies that deny requests where `aws:SecureTransport` is false. Traffic between many Nitro
instance types in the same VPC is also encrypted by the hardware automatically.

```reflect
prompt: A company keeps encrypted RDS snapshots in eu-west-1 and wants to restore them in eu-central-1 during a disaster, even if eu-west-1 is completely unavailable. How do keys affect the design?
answer: >-
  A snapshot copied to another Region must be encrypted with a key in that Region, and the copy has
  to happen before the disaster. Copy snapshots on a schedule (AWS Backup copy rules or automated
  cross-Region backups), re-encrypting them with a customer managed key in eu-central-1 — or use a
  multi-Region key so the same key material exists in both Regions. Check that the key policy in
  eu-central-1 lets the recovery roles restore with the key, and test a restore regularly. Without
  a usable key in the recovery Region, the copies can't be restored.
```
