---
title: Roles, STS and federation
minutes: 25
objectives:
  - Use AWS STS operations and know what temporary credentials contain and how long they last
  - Design cross-account access with roles, and protect third-party roles with an external ID
  - Explain iam:PassRole, service-linked roles, instance profiles and IMDSv2
  - Choose between IAM Identity Center, SAML federation and AWS Directory Service for a workforce
  - Choose between Amazon Cognito user pools and identity pools for application users
key_points:
  - STS returns an access key, a secret key and a session token that expire (15 minutes to 12 hours, 1 hour for role chaining)
  - Cross-account access is a role in the target account whose trust policy names the source account; third parties must also pass an external ID
  - "iam:PassRole controls who may hand a role to a service, which blocks privilege escalation through EC2 or Lambda"
  - IMDSv2 requires a session token for instance metadata, which defeats most SSRF attacks on instance credentials
  - IAM Identity Center is the recommended way to give a workforce access to many accounts, with permission sets and an external IdP or Active Directory as the source
  - AD Connector proxies to an on-premises directory; AWS Managed Microsoft AD runs a real AD in AWS and can trust the on-premises one
  - Cognito user pools sign users in and issue tokens; identity pools exchange tokens for temporary AWS credentials
pretest: [iam-external-id, iam-identity-center]
labs: [cross-account-access]
---

Roles are the backbone of secure access on AWS: workloads, other accounts, federated employees
and app users all end up with **temporary credentials for a role**. This lesson follows those
credentials from AWS STS to the people and programs that use them.

## AWS Security Token Service (STS)

| Operation | Who calls it | Typical use |
|---|---|---|
| `AssumeRole` | An IAM user or role | Cross-account access, role switching, workloads changing role |
| `AssumeRoleWithSAML` | A user authenticated by a SAML 2.0 identity provider | Corporate federation directly into IAM roles |
| `AssumeRoleWithWebIdentity` | A user or workload with an OIDC token | GitHub Actions, Kubernetes service accounts, (behind the scenes) Cognito |
| `GetSessionToken` | An IAM user | Short-lived credentials after MFA, for MFA-protected API calls |

Every call returns three values — an **access key ID**, a **secret access key** and a **session
token** — plus an expiry. A role session lasts from 15 minutes up to the role's maximum session
duration (1 hour by default, at most 12 hours). **Role chaining** — using a role's credentials to
assume another role — is limited to one hour.

## Cross-account access

The standard pattern gives a principal in account A access to resources in account B through a
role in B:

```mermaid
sequenceDiagram
  participant App as App role (account A)
  participant STS as AWS STS
  participant B as Bucket (account B)
  App->>STS: AssumeRole arn:aws:iam::B:role/reader
  STS-->>App: temporary credentials (reader in B)
  App->>B: GetObject with the temporary credentials
```

1. In account B, create the role with a **trust policy** naming account A (or a specific role in
   A) as principal, and a permission policy with what B is willing to share.
2. In account A, allow the caller `sts:AssumeRole` on that role's ARN.

In the console, users can **switch roles** into the other account; on the CLI a profile with
`role_arn` does the same.

### The confused deputy and external IDs

When you let a **third party** (a monitoring vendor, an auditor) assume a role in your account,
the vendor's own service is the principal — and the vendor serves many customers. Without
protection, another customer could give the vendor *your* role ARN and read your data through
the vendor. That is the **confused deputy** problem. The fix is an **external ID** that the
vendor generates per customer and that your trust policy requires:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"AWS": "arn:aws:iam::111122223333:root"},
    "Action": "sts:AssumeRole",
    "Condition": {"StringEquals": {"sts:ExternalId": "customer-7731"}}
  }]
}
```

When an AWS *service* acts on your behalf (SNS writing to your queue, CloudTrail writing to your
bucket), the equivalent protection is `aws:SourceArn` or `aws:SourceAccount` in the resource
policy.

## Roles for AWS services

- A **service role** is a role a service assumes to act for you (Lambda's execution role, an ECS
  task role). Its trust policy names the service, such as `lambda.amazonaws.com`.
- A **service-linked role** is predefined by a service, with permissions you cannot edit, and is
  created for you (for example, the role Auto Scaling uses to launch instances).
- To hand a role to a service — launch an instance with a profile, create a function with an
  execution role — the caller needs **`iam:PassRole`** on that role. Without this check, anyone
  allowed to create Lambda functions could give a function an administrator role and borrow its
  power. Scope `iam:PassRole` to specific role ARNs.

### Credentials on EC2

An **instance profile** carries a role to an EC2 instance. The SDK on the instance fetches
temporary credentials from the **instance metadata service (IMDS)** at `169.254.169.254` and
refreshes them before they expire. Require **IMDSv2**: it needs a session token obtained with a
`PUT` request, which blocks most server-side request forgery (SSRF) tricks that could otherwise
read the credentials through a vulnerable web application.

Workloads **outside AWS** (on-premises servers, other clouds) can get temporary credentials too,
through **IAM Roles Anywhere**, which trusts X.509 certificates from your certificate authority —
no long-term access keys needed.

```card
id: c-iam-passrole
front: What does iam:PassRole protect against?
back: Privilege escalation — someone giving a service (EC2, Lambda, ECS) a more powerful role than they have themselves. Only principals allowed to pass a specific role can attach it.
```

## Workforce identity: employees and contractors

| Option | What it is | When to choose it |
|---|---|---|
| **IAM Identity Center** | Central sign-in to many AWS accounts and business apps. **Permission sets** become roles in each account | The default for any multi-account organization |
| **SAML 2.0 federation to IAM** | An IdP (Entra ID, Okta, AD FS) signs users into IAM roles in one account | Existing setups, single accounts |
| **IAM users** | Long-term credentials per person | Avoid; break-glass and special cases only |

Identity Center can use its own directory, **Active Directory**, or an **external identity
provider** through SAML 2.0, with SCIM to provision users and groups automatically. Users get a
portal with the accounts and roles they may use, and short-lived CLI credentials.

**AWS Directory Service** brings Microsoft Active Directory into the picture:

| Option | What it does |
|---|---|
| **AWS Managed Microsoft AD** | A real, highly available AD in AWS (two domain controllers in different AZs). Can have a **trust** with your on-premises AD. Needed for AD-aware workloads in AWS (SQL Server, FSx for Windows, RDS for SQL Server Windows authentication) |
| **AD Connector** | A proxy that forwards sign-in requests to your **on-premises** AD; stores no directory data in AWS |
| **Simple AD** | A small, standalone Samba-based directory with basic AD features; no trusts. Closed to new customers since July 2026 |

:::exam Exam tip
*"Employees should sign in to the AWS console with their existing corporate Active Directory
credentials"* → **IAM Identity Center** with AD as the identity source (through **AD Connector**
or **AWS Managed Microsoft AD**), or SAML federation into IAM roles. Creating an IAM user per
employee is the wrong answer.
:::

## Customer identity: Amazon Cognito

Application users — customers of a mobile or web app — should not be IAM principals at all.
**Amazon Cognito** has two parts:

- **User pools** are a user directory: sign-up and sign-in, MFA, password policies, social
  sign-in (Google, Apple, Facebook, Amazon) and enterprise federation (SAML, OIDC). They issue
  **JSON Web Tokens**. An Application Load Balancer or API Gateway can check those tokens for you.
- **Identity pools** (federated identities) exchange a token — from a user pool, a social
  provider or SAML — for **temporary AWS credentials** for an IAM role, so the app can call AWS
  services directly (upload a photo to S3, write to DynamoDB). They can also hand out limited
  guest credentials.

```question
id: iam-cognito-direct
prompt: >-
  A mobile app lets signed-in users upload profile photos straight to Amazon S3 without going
  through the company's servers. Each user must only write to their own prefix. What should the
  solutions architect use?
choices:
  - text: A Cognito user pool for sign-in and a Cognito identity pool that issues temporary credentials for a role scoped with a policy variable for the user's identity
    correct: true
  - text: An IAM user per app user, with access keys stored in the app
    why: Long-term keys in a mobile app can be extracted, and IAM users do not scale to app customers.
  - text: A single access key shared by every installation of the app
    why: One leaked key exposes every user's photos.
  - text: A public bucket with a random prefix per user
    why: Public write access lets anyone upload or overwrite objects.
explanation: Identity pools turn a signed-in user into short-lived AWS credentials. A policy variable such as `${cognito-identity.amazonaws.com:sub}` in the resource ARN limits each user to their own prefix.
```

```reflect
prompt: A vendor asks for a role in your account so its SaaS tool can read your CloudWatch metrics. What do you put in the trust policy, and why?
answer: The vendor's AWS account as principal and a condition requiring the external ID the vendor issued for my company. The account principal lets only the vendor assume the role; the external ID makes sure the vendor only uses my role on my behalf, so another of its customers cannot trick it into reading my data (the confused deputy problem). The role's permission policy grants read-only access to the metrics and nothing else.
```
