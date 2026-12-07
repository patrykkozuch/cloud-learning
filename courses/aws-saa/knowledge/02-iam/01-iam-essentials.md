---
title: IAM essentials
minutes: 20
objectives:
  - Tell IAM users, groups and roles apart, and know when to use each
  - Protect the root user and apply credential best practices
  - Read the parts of a policy statement and choose between managed and inline policies
  - "Apply the evaluation rule: explicit deny beats allow, and no allow means deny"
  - Use IAM Access Analyzer and last-accessed data to move towards least privilege
key_points:
  - The root user has unrestricted access; protect it with MFA, create no access keys for it, and use it only for the few tasks that require it
  - Roles hand out temporary credentials (issued by AWS STS) and are the preferred way to give workloads and AWS services access
  - People should sign in through federation or IAM Identity Center rather than as individual IAM users with long-term keys
  - Every request is denied by default; an explicit Deny in any applicable policy always overrides an Allow
  - Customer managed policies are reusable and versioned; inline policies live and die with one identity
  - Grant least privilege — only the actions and resources a task needs — and trim it with Access Analyzer and last-accessed information
pretest: [iam-eval-deny, iam-role-ec2]
labs: [iam-least-privilege]
---

AWS Identity and Access Management (IAM) answers one question for every API call:
**is this principal allowed to perform this action on this resource?** Nearly every
architecture question on the exam has an IAM angle, so it pays to get the model right early.
IAM is a global service: users, roles and policies apply in every Region of the account.

## Identities

| Identity | Credentials | Typical use |
|---|---|---|
| **Root user** | Email + password (+ MFA) | Account-level tasks only; lock it away |
| **IAM user** | Long-term: password and/or access keys | Legacy or special cases; prefer federation for people |
| **IAM group** | None — a collection of users | Attach the same policies to many users |
| **IAM role** | Temporary, issued by STS when the role is assumed | Workloads (EC2, Lambda, ECS), cross-account access, federated people |

A role has two policies that matter: the **trust policy** says *who may assume it*, and its
**permission policies** say *what it may do* once assumed. For people, AWS recommends
**IAM Identity Center** (single sign-on) instead of individual IAM users.

Groups hold users only. They cannot contain other groups and cannot be named as a principal in a
policy — you grant access *to* a group, never *to* "anyone in group X" from a bucket policy.

:::exam Exam tip
An application on EC2 that needs to call S3 or DynamoDB gets an **IAM role attached through an
instance profile**. Answers that store access keys on the instance, in code or in user data are wrong.
:::

## The root user

The email address that created the account signs in as the **root user**, which can do
everything and cannot be limited by IAM policies in its own account. A handful of tasks need it —
changing the account's root email or closing the account, for example. For everything else:

- Turn on **MFA** for root (AWS now requires it) and store the credentials securely.
- Create **no access keys** for root; delete any that exist.
- Create an administrator identity for daily work, ideally through IAM Identity Center.
- In AWS Organizations, **centralised root access management** lets the management account
  remove root credentials from member accounts entirely and run the few privileged root tasks
  centrally, for a short session.

## Credentials for people

- **Passwords** follow an account **password policy** (length, complexity, rotation).
- **MFA**: passkeys and FIDO2 security keys, authenticator apps (virtual MFA), or hardware TOTP
  tokens. Require it for anyone with console access.
- **Access keys** are long-term secrets for the CLI and SDKs. Avoid them where a role will do;
  where they must exist, rotate them and never put them in code, AMIs or user data.
- The **credential report** lists every user and the status of their passwords, keys and MFA.

## Policies

A policy is a JSON document made of statements:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadReports",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": "arn:aws:s3:::reports-bucket/*",
      "Condition": {"Bool": {"aws:SecureTransport": "true"}}
    }
  ]
}
```

| Element | Meaning |
|---|---|
| `Effect` | `Allow` or `Deny` |
| `Action` | API actions, such as `s3:GetObject`; wildcards like `s3:Get*` are allowed |
| `Resource` | ARNs the statement applies to |
| `Condition` | Optional tests on the request: source IP, MFA, tags, encryption header, ... |
| `Principal` | Who the statement applies to — only in **resource-based** policies and trust policies |

- **Identity-based** policies attach to a user, group or role.
- **Resource-based** policies attach to a resource (an S3 bucket policy, an SQS queue policy) and
  must name a **Principal** — the identity the statement applies to.

Identity-based policies come in three kinds:

| Kind | Who maintains it | Notes |
|---|---|---|
| **AWS managed** | AWS | Convenient (`ReadOnlyAccess`, job-function policies) but often broader than you need |
| **Customer managed** | You | Reusable across identities, versioned (up to five versions, with rollback) — the usual choice |
| **Inline** | You | Embedded in one identity and deleted with it; for a strict one-to-one relationship |

## How AWS decides

Within one account, AWS combines every policy that applies to the request:

```mermaid
flowchart TD
  r[Request] --> d{Any explicit Deny?}
  d -- yes --> deny[Denied]
  d -- no --> a{Any Allow?}
  a -- yes --> allow[Allowed]
  a -- no --> implicit[Denied by default]
```

Guardrails such as service control policies (SCPs), permissions boundaries and session policies
can only *limit* what is allowed — they never grant permissions on their own.

```question
id: iam-boundary
prompt: A permissions boundary on a role allows only `s3:*`. The role's permission policy allows `s3:*` and `ec2:*`. What can the role do?
choices:
  - text: Only S3 actions
    correct: true
    why: The effective permissions are the intersection of the boundary and the identity policy.
  - text: S3 and EC2 actions
    why: A boundary caps the maximum permissions; it does not add to them.
  - text: Nothing, because the policies conflict
    why: The policies don't conflict; both allow S3.
  - text: Only EC2 actions
    why: EC2 is outside the boundary.
explanation: Permissions boundaries set the *maximum* permissions. The role can only do what both the boundary and its policies allow.
```

```card
front: An identity policy allows `s3:*`; a bucket policy explicitly denies `s3:DeleteObject` for that identity. Can it delete objects?
back: No. An explicit Deny in any applicable policy always wins.
```

## Getting to least privilege

Least privilege is a direction, not a one-off task. Start from managed policies if you must,
then tighten:

- **Last accessed information** shows which services (and for some services, which actions) an
  identity actually used, so you can remove the rest.
- **IAM Access Analyzer** finds resources shared outside your account or organization (external
  access findings), finds unused roles, keys and permissions (unused access findings), checks
  policies for errors and risky grants (policy validation), and can **generate a policy** from the
  activity recorded in CloudTrail.
- **Permissions boundaries** let you delegate: developers may create roles for their functions,
  but only roles that stay inside the boundary.

```question
id: iam-access-analyzer
prompt: >-
  A security team wants a list of every S3 bucket, KMS key and IAM role in the account that can be
  accessed by principals outside the company's AWS organization. Which tool provides this with the
  LEAST effort?
choices:
  - text: IAM Access Analyzer external access findings, with the organization as the zone of trust
    correct: true
  - text: The IAM credential report
    why: The credential report covers users' passwords, keys and MFA, not resource sharing.
  - text: A script that reads every resource policy and parses principals
    why: Possible, but Access Analyzer does this continuously and handles conditions for you.
  - text: AWS Trusted Advisor
    why: Trusted Advisor checks a few public-access cases but does not analyse every resource policy.
explanation: Access Analyzer uses automated reasoning over resource policies to report access from outside the zone of trust you choose.
```

```reflect
prompt: Why are roles with temporary credentials safer than access keys for an application?
answer: Temporary credentials expire automatically and are rotated for you, so a leaked credential is useful only briefly; long-term keys stay valid until someone notices and deletes them.
```
