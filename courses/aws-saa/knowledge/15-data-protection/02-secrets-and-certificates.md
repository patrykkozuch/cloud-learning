---
title: Secrets, parameters and certificates
minutes: 30
objectives:
  - Remove long-lived secrets where IAM roles can replace them
  - Choose between Secrets Manager and Parameter Store, and rotate and replicate secrets
  - Issue, renew and monitor TLS certificates with ACM and AWS Private CA
key_points:
  - The best secret is no secret — IAM roles give applications temporary credentials for AWS
  - Secrets Manager encrypts, rotates (with Lambda or managed rotation), versions and replicates secrets across Regions
  - Parameter Store keeps configuration in a hierarchy; SecureString parameters are encrypted with KMS; the standard tier is free
  - ACM public certificates are free on integrated services and renew automatically with DNS validation
  - ACM certificates are regional — CloudFront needs its certificate in us-east-1
pretest: [sm-rotation, ps-vs-sm]
labs: [secrets-and-config]
---

## Avoid secrets you don't need

Secrets leak from source code, configuration files, environment variables, AMIs, EC2 user data,
logs and Terraform state. Before storing a secret, ask whether the application can do without
one:

- **IAM roles** give EC2 instances (instance profiles), ECS tasks, Lambda functions and EKS pods
  temporary credentials for AWS APIs — never store access keys in an application.
- **IAM database authentication** lets RDS and Aurora clients connect with a short-lived token
  instead of a password.
- **IAM Roles Anywhere** gives servers outside AWS temporary credentials in exchange for an X.509
  certificate.

Passwords for databases, API keys of third parties and signing keys still need a safe home.

## AWS Secrets Manager

Secrets Manager stores secrets — typically JSON such as a username, password and host — encrypted
with a KMS key, and controls access with IAM policies and optional **resource policies**.

- **Rotation**: a Lambda rotation function creates a new value, sets it in the database or
  service, tests it and makes it current, on a schedule as often as every four hours. AWS provides
  templates for RDS, Aurora, Redshift and DocumentDB, and **managed rotation** lets services such
  as RDS rotate their own secrets without a function. Clients always read the `AWSCURRENT` version.
  - The **single user** strategy changes one user's password: simple, but connections opened
    during the change can briefly fail.
  - The **alternating users** strategy switches between two users, so one valid set of
    credentials always exists — for highly available applications.
- **Replication** keeps read-only copies of a secret in other Regions, each encrypted with a key
  in that Region. In a disaster you can **promote** a replica to a standalone secret.
- **Cross-account** access needs a resource policy on the secret and a customer managed KMS key
  whose key policy allows the other account (the AWS managed `aws/secretsmanager` key can't be
  shared).
- **Integrations**: RDS can manage a database's master password in Secrets Manager; ECS task
  definitions and EKS (through the Secrets Store CSI driver) inject secrets into containers;
  CloudFormation reads them with dynamic references; Lambda functions cache them with the
  Parameters and Secrets extension.

A secret costs $0.40 a month, plus $0.05 per 10,000 API calls.

```question
id: sm-third-party-rotation
prompt: >-
  An application calls a partner's API with a key that the partner lets you regenerate through
  their own API. Company policy requires the key to change every 30 days without manual work.
  Where should the key be stored, and how is it rotated?
choices:
  - text: In Secrets Manager, with a custom Lambda rotation function on a 30-day schedule that calls the partner's API
    correct: true
  - text: In a SecureString parameter, with an expiration policy
    why: Parameter policies can notify or delete at expiry; they can't create a new key.
  - text: In an encrypted environment variable of the application's Lambda function
    why: Needs a manual update and a redeployment every time.
  - text: In Secrets Manager with managed rotation
    why: Managed rotation exists only for AWS services that manage their own secrets, not for a partner's API.
explanation: >-
  Secrets Manager runs any rotation logic you write in Lambda on a schedule, with staging labels so
  clients move to the new key safely.
```

## Parameter Store

**AWS Systems Manager Parameter Store** keeps configuration in a hierarchy of names such as
`/orders/prod/db-host`, read with `GetParametersByPath`. Parameters are versioned and changes can
trigger EventBridge rules.

| Type | Use |
|---|---|
| `String`, `StringList` | Plain settings such as host names, feature flags, log levels |
| `SecureString` | Secrets, encrypted with an AWS managed or customer managed KMS key |

The **standard tier** is free: up to 10,000 parameters per account and Region, values up to
4 KB. The **advanced tier** costs extra and allows 100,000 parameters, 8 KB values and
**parameter policies** such as expiration. AWS also publishes **public parameters** — for example,
the ID of the latest Amazon Linux AMI in each Region — and a parameter path can reference a
Secrets Manager secret.

```card
id: c-sm-vs-ps
front: Secrets Manager or Parameter Store?
back: Secrets Manager — built-in rotation (Lambda or managed), cross-Region replicas, resource policies for cross-account access, RDS integration; $0.40 per secret a month. Parameter Store — hierarchical configuration and SecureString secrets without rotation; standard parameters are free. Rotation or replication required → Secrets Manager; plain config or cost first → Parameter Store.
```

:::exam
*"Automatically rotate database credentials every 30 days"* → **Secrets Manager**. *"Store
configuration values and some secrets at the lowest cost, no rotation needed"* → **Parameter
Store** (SecureString for the secrets). *"The application in the DR Region needs the same
secret"* → Secrets Manager **replication**.
:::

## Certificates with ACM

**AWS Certificate Manager (ACM)** issues and manages TLS certificates:

- **Public certificates** are free for use with integrated services — Elastic Load Balancing,
  CloudFront, API Gateway and others — whose private keys you never handle. With **DNS
  validation**, ACM renews them automatically as long as the validation CNAME record stays in
  place. Since February 2026 they are valid for 198 days, and ACM renews them well before expiry.
- **Email validation** is being retired: no new email-validated certificates from March 2027, and
  no renewals after September 2027. Use DNS validation.
- **Exportable public certificates** (since June 2025) can be used anywhere, such as on EC2
  instances or on premises, for a fee per certificate.
- **Imported certificates** from another CA are not renewed by ACM. Watch their expiry with the
  ACM expiration events in EventBridge or the AWS Config rule `acm-certificate-expiration-check`.
- Certificates are **regional**: request one in each Region where a load balancer uses it, and
  in **us-east-1** for CloudFront.

**AWS Private CA** runs a private certificate authority for internal names: service-to-service
mutual TLS, IoT devices, internal load balancers. ACM can issue and renew private certificates
from it.

```question
id: acm-imported-expiry
domain: resilient
prompt: >-
  A company imported a certificate from a third-party CA into ACM for its Application Load
  Balancer. Last year the certificate expired unnoticed and caused an outage. What should be done
  to prevent this with the LEAST effort?
choices:
  - text: Replace it with an ACM public certificate validated through DNS, which ACM renews automatically
    correct: true
  - text: Ask ACM to renew the imported certificate
    why: ACM never renews imported certificates.
  - text: Store the certificate in Secrets Manager with rotation
    why: The load balancer uses certificates from ACM, and rotation would still need a CA to issue a new certificate.
  - text: Create a calendar reminder for the operations team
    why: Manual, and the cause of last year's outage.
explanation: >-
  ACM public certificates on integrated services renew themselves. If the third-party certificate
  must stay, alarm on ACM's expiration events instead.
```

```reflect
prompt: A team keeps a database password in an environment variable of its ECS task definition, checked into Git. List the changes you would make, from quickest win to best design.
answer: >-
  First, change the password, since it is in Git history. Then move it to Secrets Manager (or a
  SecureString parameter) and reference it from the task definition's secrets field, so ECS injects
  it at start and only the task execution role can read it. Encrypt it with a customer managed key
  if access to it must be audited and limited separately. Turn on rotation (managed rotation if
  RDS manages the master password) and make the application re-read the secret when a connection
  fails. Best of all, use IAM database authentication where the engine supports it, so the task
  role's temporary credentials replace the password entirely.
```
