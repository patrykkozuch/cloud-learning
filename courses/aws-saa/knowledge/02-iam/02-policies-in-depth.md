---
title: Policies in depth
minutes: 25
objectives:
  - List the policy types and say which ones grant and which only limit
  - Predict the outcome of a request across policy types, including cross-account requests
  - Write conditions with global keys such as aws:PrincipalOrgID, aws:SourceVpce and aws:SecureTransport
  - Choose between role-based and attribute-based access control
key_points:
  - Identity-based and resource-based policies grant; SCPs, RCPs, permissions boundaries and session policies only set limits
  - "An explicit Deny anywhere wins; otherwise every limiting policy must allow and at least one granting policy must allow"
  - Cross-account access needs both sides to agree — the caller's identity policy and the resource's policy (or a role in the target account)
  - A KMS key policy must allow access to the key; IAM policies alone are not enough unless the key policy delegates to the account
  - "aws:PrincipalOrgID in a resource policy grants every account in your organization without listing account IDs"
  - "ABAC grants by matching tags (aws:PrincipalTag against aws:ResourceTag), so new resources and teams need no policy changes"
pretest: [iam-cross-account-eval, iam-condition-org]
---

The essentials lesson gave the short version of policy evaluation: deny wins, and no allow means
deny. That is enough for a single account with identity policies. Real architectures add bucket
policies, organization guardrails, boundaries and other accounts, and the exam expects you to
reason through them.

## Policy types

| Type | Attached to | Grants? | Typical use |
|---|---|---|---|
| **Identity-based** | User, group, role | Yes | What an identity may do |
| **Resource-based** | S3 bucket, SQS queue, SNS topic, KMS key, Lambda function, Secrets Manager secret, ... | Yes | Who may use this resource, including other accounts and AWS services |
| **Permissions boundary** | User or role | No — sets a maximum | Safe delegation of role creation |
| **Service control policy (SCP)** | Organization root, OU or account | No — sets a maximum for principals | Organization-wide guardrails ("nobody may leave eu-* Regions") |
| **Resource control policy (RCP)** | Organization root, OU or account | No — sets a maximum for resources | Organization-wide limits on who can reach your resources |
| **Session policy** | Passed when assuming a role or federating | No — narrows one session | Hand out a temporary, narrower slice of a role |
| **VPC endpoint policy** | A VPC endpoint | No — filters traffic through the endpoint | "This endpoint may only reach our buckets" |
| **ACLs** (legacy) | S3 buckets and objects | Yes | Disabled by default on new buckets; avoid |

## The full evaluation logic

For a request within one account, AWS evaluates roughly in this order:

```mermaid
flowchart TD
  start[Request] --> deny{Explicit Deny in any policy?}
  deny -- yes --> D1[Denied]
  deny -- no --> org{Do SCPs and RCPs allow it?}
  org -- no --> D2[Denied]
  org -- yes --> res{Does a resource-based policy allow it?}
  res -- yes --> A1[Allowed*]
  res -- no --> id{Does an identity-based policy allow it?}
  id -- no --> D3[Denied]
  id -- yes --> pb{Permissions boundary and session policy allow it?}
  pb -- no --> D4[Denied]
  pb -- yes --> A2[Allowed]
```

\* Within one account, a resource-based policy that names a role or user can allow a request on
its own; boundaries and session policies still apply in some cases. You will not need those edge
cases on the exam — remember the shape: **deny wins, limits must allow, something must grant.**

### Across accounts

When a principal in account A calls a resource in account B, **both accounts must agree**:

- account A's identity policy must allow the action on B's resource, **and**
- B's resource-based policy must allow A's principal.

The alternative is a **role in account B** that A's principals may assume: then the request is
made by a principal of account B and only B's policies matter. Not every service supports
resource-based policies, so cross-account roles are the general-purpose tool.

:::warning KMS is different
For KMS, the **key policy** is the primary control. An IAM policy that allows `kms:Decrypt` does
nothing unless the key policy allows the account (or the role) to use the key. Cross-account
encryption therefore needs the key policy in the key's account *and* an IAM policy in the
caller's account.
:::

```question
id: iam-cross-account-bucket
prompt: >-
  A role in account A has an identity policy that allows `s3:GetObject` on a bucket in account B.
  The bucket policy in account B does not mention account A. What happens when the role reads an
  object?
choices:
  - text: Access is denied, because the bucket policy in account B does not allow account A
    correct: true
  - text: Access is allowed, because the role's identity policy allows the action
    why: Across accounts, the resource owner must also grant access.
  - text: Access is allowed only if both accounts are in the same organization
    why: Being in one organization does not grant access by itself.
  - text: Access is allowed for objects encrypted with SSE-S3 only
    why: Encryption type does not change the authorization requirement.
explanation: Cross-account requests need an allow on both sides — the caller's identity policy and the bucket policy. Alternatively, account B can offer a role for account A to assume.
```

## Conditions

Conditions make policies precise. A few global keys appear in many exam answers:

| Condition key | Use |
|---|---|
| `aws:PrincipalOrgID` | Allow every account in your organization, without listing account IDs |
| `aws:SourceIp` | Restrict calls to corporate IP ranges (public IPs only — not traffic through VPC endpoints) |
| `aws:SourceVpce`, `aws:SourceVpc` | Allow only requests that arrive through a given VPC endpoint or VPC |
| `aws:SecureTransport` | Deny requests not made over TLS |
| `aws:MultiFactorAuthPresent` | Require MFA for sensitive actions |
| `aws:RequestedRegion` | Limit which Regions may be used |
| `aws:PrincipalTag/…`, `aws:ResourceTag/…`, `aws:RequestTag/…` | Attribute-based access control |
| `aws:SourceArn`, `aws:SourceAccount` | When a *service* acts for you, make sure it acts for *your* resource (prevents the confused deputy problem) |

Service-specific keys add more, such as `s3:x-amz-server-side-encryption` or `ec2:InstanceType`.
Operators include `StringEquals`, `StringLike`, `ArnLike`, `IpAddress`, `Bool`,
`NumericLessThan` and `DateGreaterThan`; adding `IfExists` makes a condition pass when the key is
absent, and `ForAnyValue` / `ForAllValues` compare multi-valued keys.

A bucket policy that lets every account in the organization read reports — and nothing else:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "OrgRead",
    "Effect": "Allow",
    "Principal": "*",
    "Action": "s3:GetObject",
    "Resource": "arn:aws:s3:::acme-shared-reports/*",
    "Condition": {"StringEquals": {"aws:PrincipalOrgID": "o-a1b2c3d4e5"}}
  }]
}
```

A guardrail that denies everything outside two Regions, except global services that must work
(attach it as an SCP; AWS's published example exempts a longer list of global services):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "DenyOtherRegions",
    "Effect": "Deny",
    "NotAction": ["iam:*", "organizations:*", "route53:*", "cloudfront:*", "sts:*", "support:*"],
    "Resource": "*",
    "Condition": {"StringNotEquals": {"aws:RequestedRegion": ["eu-central-1", "eu-west-1"]}}
  }]
}
```

`NotAction` with `Deny` means "deny everything except these". With `Allow` it is dangerous: it
grants every action you did not list, including ones AWS adds in the future.

```card
id: c-iam-principalorgid
front: How do you let every account in your organization use a bucket without listing account IDs?
back: "A bucket policy statement with `\"Principal\": \"*\"` and the condition `aws:PrincipalOrgID` equal to your organization ID."
```

## Policy variables and ABAC

**Policy variables** are filled in at request time. This statement gives each user their own
"home folder" in a shared bucket:

```json
{
  "Effect": "Allow",
  "Action": ["s3:GetObject", "s3:PutObject"],
  "Resource": "arn:aws:s3:::acme-home/${aws:username}/*"
}
```

**Attribute-based access control (ABAC)** compares tags. Instead of a policy per project, one
policy says "you may manage resources whose `project` tag equals your own `project` tag":

```json
{
  "Effect": "Allow",
  "Action": ["ec2:StartInstances", "ec2:StopInstances"],
  "Resource": "*",
  "Condition": {"StringEquals": {"aws:ResourceTag/project": "${aws:PrincipalTag/project}"}}
}
```

| | Role-based (RBAC) | Attribute-based (ABAC) |
|---|---|---|
| Grants by | Job function: one policy per role | Matching tags on principals and resources |
| New project or resource | Edit policies | Tag it; no policy change |
| Fits | Few, stable roles | Many teams and fast-growing resources |

```question
id: iam-abac
prompt: >-
  A company adds dozens of projects each month. Developers may only start and stop EC2 instances
  belonging to their own project. Which approach needs the LEAST ongoing policy maintenance?
choices:
  - text: Tag principals and instances with a project tag and use one policy that compares aws:PrincipalTag with aws:ResourceTag
    correct: true
  - text: Create an IAM group and a customer managed policy per project, listing instance ARNs
    why: Every new project and instance means policy edits.
  - text: Give developers `AmazonEC2FullAccess` and audit with CloudTrail
    why: Detects misuse after the fact; does not enforce the rule.
  - text: Put each project in a separate VPC
    why: Network isolation does not control EC2 API permissions.
explanation: ABAC scales with tags. New projects only need correctly tagged principals and resources.
```

```reflect
prompt: Explain why a permissions boundary or an SCP can never be the reason a request is allowed.
answer: They are limits, not grants. AWS only allows a request when some identity-based or resource-based policy allows it; boundaries, SCPs, RCPs and session policies can only remove permissions from that set. A request that only a boundary "allows" is still denied by default.
```
