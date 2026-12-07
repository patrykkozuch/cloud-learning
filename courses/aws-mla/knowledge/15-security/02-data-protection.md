---
title: Protecting data, models and credentials
minutes: 25
objectives:
  - Encrypt ML data and artifacts at rest and in transit with AWS KMS and TLS, including across accounts
  - Find and minimize sensitive data in datasets with Macie and redaction before it reaches training or prompts
  - Apply fine-grained access to datasets with Lake Formation and S3 access controls
  - Authenticate to foundation models and third-party services with IAM roles, Bedrock API keys and Secrets Manager
key_points:
  - "Customer managed KMS keys give you control and audit of key use: set them on job volumes, outputs, endpoints, data capture, Feature Store, Studio storage and Bedrock resources"
  - "Reading encrypted data needs two permissions - the data (S3) and the key (kms:Decrypt allowed by the key policy); cross-account use needs both accounts to agree"
  - "Macie finds personal data in S3; redact or remove it before training, fine-tuning or indexing, and keep guardrails for run time"
  - "Prefer IAM roles and temporary credentials; Bedrock short-term API keys (up to 12 hours) suit bearer-token tools; long-term keys are for exploration only"
  - "Bedrock doesn't use your prompts or completions to train models; choose geographic inference profiles when data must stay in a geography"
pretest: [sc-kms-decrypt, sc-macie]
labs: [secure-ml-data]
---

ML systems copy data more than most applications: raw data becomes features, training sets,
model artifacts, captured requests, logs, embeddings and prompts. Each copy needs the same
protection as the original.

## Encryption at rest

AWS KMS offers three kinds of keys: **AWS owned** (invisible to you), **AWS managed**
(`aws/s3`, `aws/sagemaker`, used automatically) and **customer managed** keys, whose policies,
rotation and use you control and audit in CloudTrail. Regulated workloads usually require customer
managed keys.

| Where | Setting |
|---|---|
| S3 data | Default encryption with SSE-KMS and S3 Bucket Keys (fewer KMS requests, lower cost) |
| Training and processing jobs | `VolumeKmsKeyId` for attached storage, `OutputDataConfig.KmsKeyId` for outputs |
| Endpoints | `KmsKeyId` on the endpoint configuration for attached storage; `DataCaptureConfig.KmsKeyId` for captured data |
| Feature Store, Studio | Offline and online store keys; the domain's key for its storage |
| Bedrock | Keys for customized models, knowledge bases, agents, guardrails, evaluation and batch jobs; your own key on the invocation log destination |

Key policies decide who may use a key. A role reading SSE-KMS data needs `kms:Decrypt` on the
key in addition to `s3:GetObject`, and the key policy must allow that (usually by enabling IAM
policies for the account). Conditions such as `kms:ViaService` limit a key to use through a
particular service.

```question
id: sc-q-cross-account-kms
prompt: A production account deploys a model whose artifact sits in a development account bucket encrypted with the development account's customer managed key. Endpoint creation fails with a KMS access denied error. The bucket policy already allows the production endpoint's execution role. What else is required?
choices:
  - text: The key policy in the development account must allow the production account (or role) to use the key, and the production role's IAM policy must allow kms:Decrypt on that key ARN
    correct: true
  - text: Nothing; KMS keys are global across accounts
    why: Keys are Regional and private to their account unless the key policy allows others.
  - text: Copy the AWS managed aws/s3 key to production
    why: AWS managed keys can't be shared across accounts, which is a reason to use customer managed keys for shared artifacts.
  - text: Disable encryption on the bucket
explanation: Cross-account use of a key needs both sides - the key policy in the owning account and IAM permissions in the using account.
```

## Encryption in transit

- All AWS APIs use TLS; enforce it on buckets with a deny on `aws:SecureTransport` false.
- **Inter-container traffic encryption** protects traffic between instances in distributed
  training and processing (it slows training somewhat).
- Endpoints are called over HTTPS; keep the hop from your application private with interface
  endpoints, as the next lesson shows.

## Finding and minimizing sensitive data

| Tool | Use |
|---|---|
| **Amazon Macie** | Discovers personal and sensitive data in S3 with managed and custom data identifiers, per object |
| AWS Glue sensitive data detection | Finds and redacts PII in ETL jobs |
| Amazon Comprehend `DetectPiiEntities` | Finds PII in text with offsets, for redaction pipelines |
| Bedrock Guardrails sensitive information filters | Masks or blocks PII in prompts and responses at run time |

Remove or redact what the model doesn't need before training, fine-tuning or indexing: a model
can memorize and repeat training data, and a knowledge base returns whatever it indexed. Keep
only the features you need, pseudonymize identifiers and set retention on raw data, captured
requests and logs.

## Fine-grained access to datasets

- **AWS Lake Formation** grants table, column, row and cell-level access, with LF-tags for scale,
  enforced in Athena, Glue, EMR and Redshift Spectrum.
- **S3 access points** give each application its own policy and network origin for a shared
  bucket; **S3 Access Grants** map corporate directory identities to prefixes.
- **Bucket policies** add organization-wide guardrails such as TLS only, approved VPC endpoints
  only and your organization's principals only.

## Authenticating to models and services

| Option | When |
|---|---|
| **IAM roles with temporary credentials** (SigV4) | The default for code on AWS: Lambda, ECS, EKS, EC2, SageMaker AI; IAM Identity Center for people |
| **Bedrock short-term API key** | Tools that only accept a bearer token; inherits the generating session's permissions and lasts up to 12 hours |
| **Bedrock long-term API key** | Exploration only; an IAM service-specific credential with an expiry, which you can deactivate, reset or delete |
| **AWS Secrets Manager** | Credentials for third-party model APIs, vector stores and databases, encrypted with KMS and rotated |
| **AgentCore Identity** | OAuth tokens and API keys that agents use to call tools on a user's behalf |

API keys are passed in the `Authorization: Bearer` header (or the `AWS_BEARER_TOKEN_BEDROCK`
environment variable for the SDKs). Administrators control them with `bedrock:CallWithBearerToken`,
the `bedrock:BearerTokenType` condition key (`SHORT_TERM` or `LONG_TERM`) and
`iam:ServiceSpecificCredentialAgeDays`.

```question
id: sc-q-leaked-key
prompt: A long-term Bedrock API key was committed to a public Git repository an hour ago. What should be done first?
choices:
  - text: Deactivate or delete the service-specific credential immediately, review CloudTrail for its use, then move the workload to IAM roles or short-term keys
    correct: true
  - text: Delete the Git commit and keep using the key
    why: The key may already be copied; removing the commit doesn't revoke it.
  - text: Wait for the key's expiry date
  - text: Rotate the AWS account root password
explanation: Revoke first, investigate second, then remove the need for long-lived secrets.
```

## Data handling in Amazon Bedrock

- Bedrock doesn't store or use your prompts and completions to train AWS or third-party models,
  and model providers have no access to them.
- Data stays in the Region you call unless you use **cross-Region inference**: geographic
  profiles (`us.`, `eu.`, `jp.` and others) stay within that geography, while `global.` profiles
  can route to any supported commercial Region. Use SCPs to require geographic profiles where
  residency rules apply.
- Invocation logs, traces and evaluation outputs can contain sensitive text, so protect their
  destinations with KMS, access policies and retention limits.

```card
id: sc-c-kms-in-ml
front: Where do you set customer managed KMS keys in a SageMaker AI workflow?
back: S3 default encryption for data; VolumeKmsKeyId and OutputDataConfig.KmsKeyId on training and processing jobs; KmsKeyId on endpoint configurations; DataCaptureConfig.KmsKeyId for captured requests; Feature Store online and offline stores; the Studio domain's storage. Roles also need kms:Decrypt or GenerateDataKey allowed by the key policy.
```

```card
id: sc-c-fm-authentication
front: How should applications and people authenticate to Bedrock and third-party model APIs?
back: IAM roles with temporary credentials by default; Bedrock short-term API keys (up to 12 hours, the session's permissions) for bearer-token tools; long-term API keys only for exploration, with expiry; Secrets Manager for third-party API keys and database credentials; AgentCore Identity for agents' OAuth tokens.
```

```reflect
prompt: "A hospital wants to fine-tune a model on clinical notes and serve it through Bedrock. List the data protection controls from raw data to production logs."
answer: "Raw notes in a bucket with SSE-KMS (customer managed key), TLS-only and VPC-endpoint-only bucket policies, Lake Formation for structured data; Macie or Comprehend Medical to find PHI, then redact or pseudonymize before building the fine-tuning set; customization job with a KMS key and a service role limited to the training prefix; the custom model encrypted with the customer key; inference only in the approved Region or a geographic profile; guardrail PII filters at run time; invocation logs to a KMS-encrypted bucket with restricted access and retention; CloudTrail for key and API use; IAM roles instead of long-term keys."
```
