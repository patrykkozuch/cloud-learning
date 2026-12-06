---
title: IAM essentials
minutes: 15
objectives:
  - Tell IAM users, groups and roles apart, and know when to use each
  - Read the parts of a policy statement
  - "Apply the evaluation rule: explicit deny beats allow, and no allow means deny"
key_points:
  - The root user has unrestricted access; protect it with MFA and do not use it for daily work
  - Roles hand out temporary credentials (issued by AWS STS) and are the preferred way to give workloads and AWS services access
  - Every request is denied by default; an explicit Deny in any applicable policy always overrides an Allow
  - Grant least privilege — only the actions and resources a task needs
pretest: [iam-eval-deny, iam-role-ec2]
labs: [iam-least-privilege]
---

AWS Identity and Access Management (IAM) answers one question for every API call:
**is this principal allowed to perform this action on this resource?** Nearly every
architecture question on the exam has an IAM angle, so it pays to get the model right early.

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

:::exam Exam tip
An application on EC2 that needs to call S3 or DynamoDB gets an **IAM role attached through an
instance profile**. Answers that store access keys on the instance, in code or in user data are wrong.
:::

## Policies

A policy is a JSON document made of statements:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": "arn:aws:s3:::reports-bucket/*",
      "Condition": {"Bool": {"aws:SecureTransport": "true"}}
    }
  ]
}
```

- **Identity-based** policies attach to a user, group or role.
- **Resource-based** policies attach to a resource (an S3 bucket policy, an SQS queue policy) and
  must name a **Principal** — the identity the statement applies to.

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
  - text: Only EC2 actions
explanation: Permissions boundaries set the *maximum* permissions. The role can only do what both the boundary and its policies allow.
```

```card
front: An identity policy allows `s3:*`; a bucket policy explicitly denies `s3:DeleteObject` for that identity. Can it delete objects?
back: No. An explicit Deny in any applicable policy always wins.
```

```reflect
prompt: Why are roles with temporary credentials safer than access keys for an application?
answer: Temporary credentials expire automatically and are rotated for you, so a leaked credential is useful only briefly; long-term keys stay valid until someone notices and deletes them.
```
