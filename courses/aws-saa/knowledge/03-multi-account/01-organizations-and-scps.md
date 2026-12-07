---
title: AWS Organizations and service control policies
minutes: 25
objectives:
  - Explain why a multi-account strategy is safer and easier to operate than one big account
  - Structure accounts into organizational units by function and environment
  - Write service control policies and predict whom they affect
  - Use resource control policies and condition keys to build a data perimeter
key_points:
  - An AWS account is the strongest isolation boundary — for security, quotas, billing and blast radius
  - Organizations gives one bill with pooled volume pricing and shared Reserved Instance and Savings Plans discounts
  - SCPs cap what IAM users and roles in member accounts can do, including the member accounts' root users; they never grant
  - SCPs do not affect the management account or service-linked roles, so keep workloads out of the management account
  - An action must be allowed by the SCPs at every level from the root down to the account; a Deny anywhere on that path wins
  - RCPs cap what can be done to resources in member accounts, whoever the caller is — the tool for "no access from outside our organization"
  - Delegate service administration (GuardDuty, Security Hub, Config, Backup) to a member account instead of using the management account
pretest: [org-scp-admin, org-scp-mgmt]
---

A single AWS account holding production, test and every team's experiments is easy to start and
hard to secure. One over-broad policy, one compromised key or one runaway test can touch
everything. The exam expects you to recommend **many accounts, governed centrally**.

## Why many accounts

An account is the strongest boundary AWS offers:

- **Security**: no access crosses accounts unless someone grants it explicitly.
- **Blast radius**: a mistake or compromise in a sandbox account cannot touch production.
- **Quotas**: service quotas are per account (and Region), so a noisy workload does not starve others.
- **Billing**: costs are naturally separated per team, product or environment.
- **Compliance scope**: an auditor can review the PCI accounts, not the whole company.

## AWS Organizations

**AWS Organizations** groups accounts under one **management account**:

```mermaid
flowchart TB
  root["Root"] --> sec["OU: Security"]
  root --> infra["OU: Infrastructure"]
  root --> wl["OU: Workloads"]
  root --> sb["OU: Sandbox"]
  sec --> la["Log archive account"]
  sec --> audit["Security tooling account"]
  infra --> net["Network account"]
  wl --> prod["OU: Prod"]
  wl --> nonprod["OU: Non-prod"]
  prod --> p1["Shop prod account"]
  nonprod --> n1["Shop test account"]
  sb --> s1["Developer sandboxes"]
```

- **Organizational units (OUs)** group accounts so you can apply policies to the group. Group by
  *function and controls* (security, infrastructure, workloads by environment, sandbox), not by
  the company's org chart, which changes more often.
- **Consolidated billing** gives one bill for every account. Usage is pooled for **volume pricing
  tiers** (S3 storage, data transfer), and **Reserved Instance and Savings Plans discounts are
  shared** across accounts by default (you can turn sharing off per account).
- New accounts can be **created** inside the organization (with an `OrganizationAccountAccessRole`
  the management account can assume) or **invited**.
- Organizations has two feature sets: consolidated billing only, or **all features**, which you
  need for policies.

## Service control policies (SCPs)

An SCP is a JSON policy attached to the root, an OU or an account. It sets the **maximum
permissions** for IAM users and roles in the affected member accounts:

- SCPs **never grant** anything. A principal still needs an IAM policy that allows the action.
- They apply to **everyone in member accounts, including the account's root user**.
- They do **not** apply to the **management account**, or to **service-linked roles**.
- An action must be allowed by an SCP **at every level** from the root to the account; a Deny at
  any level wins.

By default every node carries the AWS managed `FullAWSAccess` SCP, so attaching a new SCP that
*denies* specific actions is the usual **deny-list** strategy. An **allow-list** strategy removes
`FullAWSAccess` and allows only named services — tighter, but more work to maintain.

```question
id: org-scp-path
prompt: >-
  The root has `FullAWSAccess`. The Workloads OU has an SCP that denies `ec2:*` outside
  eu-west-1. The Prod OU (inside Workloads) has `FullAWSAccess`. An administrator in a Prod
  account with `AdministratorAccess` launches an instance in us-east-1. What happens?
choices:
  - text: The launch is denied, because the Deny on the Workloads OU applies to every account below it
    correct: true
  - text: The launch succeeds, because the Prod OU's FullAWSAccess overrides the parent's Deny
    why: Child OUs cannot override a parent's Deny; all SCPs on the path apply.
  - text: The launch succeeds, because AdministratorAccess bypasses SCPs
    why: SCPs limit every IAM principal in member accounts, administrators included.
  - text: The launch is denied only for the root user of the account
    why: SCPs affect all users and roles in the account, not just root.
explanation: Effective SCP permissions are evaluated along the whole path from the root to the account. A Deny anywhere on the path wins.
```

Common guardrails:

| Guardrail | Typical SCP statement |
|---|---|
| Stay in approved Regions | Deny `*` with `aws:RequestedRegion` not in a list (exempting global services) |
| Protect security tooling | Deny `cloudtrail:StopLogging`, `cloudtrail:DeleteTrail`, `guardduty:DeleteDetector`, `config:StopConfigurationRecorder` |
| Stay in the organization | Deny `organizations:LeaveOrganization` |
| Lock down member root users | Deny `*` when `aws:PrincipalArn` is the account root |
| Require encryption | Deny `ec2:CreateVolume` when `ec2:Encrypted` is false |
| Keep sandboxes cheap | Deny `ec2:RunInstances` unless `ec2:InstanceType` matches small types |

Exempting a break-glass or platform role from a guardrail is usually done with a condition such
as `ArnNotLike` on `aws:PrincipalArn`.

:::exam Exam tip
*"Prevent any user, including administrators, in all accounts from …"* → an **SCP**. If the
scenario says the restriction must also apply to the **management account**, an SCP is not enough
— which is one reason to run no workloads there.
:::

```card
id: c-org-scp-scope
front: Whom do SCPs affect, and whom not?
back: All IAM users and roles in member accounts, including the member accounts' root users. Not the management account, and not service-linked roles.
```

## Resource control policies and the data perimeter

SCPs limit what *your principals* can do. **Resource control policies (RCPs)** limit what can be
done *to your resources* in member accounts — whoever the caller is, including principals from
other accounts. They support services such as S3, STS, KMS, SQS and Secrets Manager. An RCP that
denies `s3:*` unless `aws:PrincipalOrgID` equals your organization ID means that **no bucket in
the organization can be opened to outsiders**, even if someone writes a careless bucket policy.

Together they build a **data perimeter**: only trusted identities, accessing trusted resources,
from expected networks.

| Perimeter | Question | Tools |
|---|---|---|
| Identity | Only our principals may access our resources | RCPs and resource policies with `aws:PrincipalOrgID` |
| Resource | Our principals may only access our resources | SCPs and VPC endpoint policies with `aws:ResourceOrgID` |
| Network | Only from our networks | `aws:SourceVpce`, `aws:SourceVpc`, `aws:SourceIp` conditions |

## Other organization policies

- **Tag policies** standardise tag keys and values (for cost allocation and ABAC).
- **Backup policies** deploy AWS Backup plans to accounts centrally.
- **AI services opt-out policies** stop AWS AI services from storing content to improve their models.
- **Declarative policies** enforce a service configuration across accounts — for example, require
  IMDSv2 for new instances or block public sharing of AMIs and EBS snapshots — even for new
  features of those services.

## Delegated administrators

Security services can be run organization-wide from a **delegated administrator** member account
(often the security tooling account): GuardDuty, Security Hub, Macie, Config aggregators,
Firewall Manager, IAM Access Analyzer, AWS Backup and more. That keeps day-to-day work out of the
management account, which should be used only for organization management and billing.

```reflect
prompt: Why is "keep the management account empty of workloads" a recurring piece of advice?
answer: SCPs do not apply to the management account, so nothing in it can be fenced in by organization guardrails, and whoever controls it controls the whole organization. Keeping it for billing and organization management only — and delegating service administration to member accounts — limits who needs access to it and what an attacker could do there.
```
