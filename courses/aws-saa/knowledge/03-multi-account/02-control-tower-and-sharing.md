---
title: Control Tower, centralised logging and resource sharing
minutes: 20
objectives:
  - Describe what an AWS Control Tower landing zone sets up and how its controls work
  - Centralise CloudTrail, Config and security findings across accounts
  - Share subnets, transit gateways and other resources with AWS RAM
  - Offer approved, self-service infrastructure with Service Catalog and StackSets
key_points:
  - Control Tower builds a best-practice landing zone — log archive and audit accounts, OUs, Identity Center, organization-wide CloudTrail and Config — and vends new accounts with Account Factory
  - Control Tower controls are preventive (SCPs and RCPs), detective (AWS Config rules) or proactive (CloudFormation hooks that check resources before they are created)
  - An organization trail sends every account's CloudTrail events to one bucket in the log archive account, where member accounts cannot change it
  - AWS RAM shares resources such as subnets, transit gateways, Route 53 Resolver rules and prefix lists without copying them
  - With VPC sharing, a network team owns the VPC and other accounts launch resources into shared subnets
  - Service Catalog lets users launch approved products through a launch role, without broad IAM permissions of their own
pretest: [org-ct-detective, org-ram-subnets]
labs: [org-guardrails]
---

Organizations gives you the building blocks: accounts, OUs and policies. Assembling them into a
secure, well-logged environment by hand takes weeks. This lesson covers the managed way to do it,
and how accounts share what they need without breaking isolation.

## AWS Control Tower

**AWS Control Tower** sets up and governs a multi-account **landing zone** that follows AWS best
practices:

- A **Security OU** with a **Log Archive** account (central, protected storage for CloudTrail and
  Config logs) and an **Audit** account (cross-account read and notification access for the
  security team).
- An organization-wide **CloudTrail** trail and **AWS Config** recording in every governed account.
- **IAM Identity Center** for single sign-on.
- **Account Factory** to vend new accounts with the same baseline (network settings, OU,
  Identity Center access). *Account Factory for Terraform (AFT)* does the same from a Git pipeline.
- A **dashboard** that shows accounts, enabled controls and non-compliant resources, and detects
  **drift** when someone changes the landing zone by hand.

### Controls

Control Tower's **controls** (formerly *guardrails*) come in three behaviours:

| Behaviour | Implemented with | Effect | Example |
|---|---|---|---|
| **Preventive** | SCPs and RCPs | Stops the action | Disallow changes to the CloudTrail configuration |
| **Detective** | AWS Config rules | Reports non-compliant resources | Detect whether public read access to S3 buckets is allowed |
| **Proactive** | CloudFormation hooks | Checks resources *before* CloudFormation creates them | Require encryption on new RDS instances |

Controls are grouped by guidance — **mandatory** (always on), **strongly recommended** and
**elective** — and you enable them per OU.

```question
id: org-ct-new-accounts
prompt: >-
  A company is starting its AWS journey and wants a secure multi-account environment with
  centralised logging, single sign-on and preventive and detective guardrails, set up with the
  LEAST effort. New accounts must get the same baseline automatically. What should a solutions
  architect recommend?
choices:
  - text: Set up AWS Control Tower and create new accounts with Account Factory
    correct: true
  - text: Create accounts in AWS Organizations and write SCPs, Config rules and CloudTrail trails by hand in each
    why: Works, but it is exactly the manual effort Control Tower automates.
  - text: Use a single account with one VPC per team
    why: Gives up the isolation of separate accounts.
  - text: Use AWS Service Catalog to create the accounts
    why: Service Catalog offers approved products; the landing zone and controls come from Control Tower.
explanation: Control Tower automates the landing zone, its controls and account vending, and keeps checking for drift.
```

## Centralised logging and security

Whether or not you use Control Tower, the pattern is the same:

- **CloudTrail organization trail**: created in the management account (or a delegated
  administrator), it logs every account's events to one S3 bucket in the **log archive** account.
  Member accounts can see the trail but cannot change or delete it. Protect the bucket with
  Object Lock or tight bucket policies, and turn on **log file validation** to detect tampering.
- **AWS Config aggregator**: one view of resource configuration and compliance across accounts
  and Regions.
- **Security Hub**, **GuardDuty** and **Macie** with a **delegated administrator** in the
  security tooling account, so findings from every account land in one place.

```card
id: c-org-log-archive
front: Where should an organization's CloudTrail logs live?
back: In a dedicated log archive account's S3 bucket, written by an organization trail, so that member accounts cannot change or delete them.
```

## Sharing resources with AWS RAM

Separate accounts sometimes need the *same* resource. **AWS Resource Access Manager (RAM)**
shares resources with other accounts, OUs or the whole organization — no copies, one owner:

| Shared resource | Why |
|---|---|
| **VPC subnets** | VPC sharing: one network account owns the VPC; application accounts launch instances, databases and load balancers into shared subnets |
| **Transit gateways** | Every account attaches its VPCs to one central hub |
| **Route 53 Resolver rules** | Consistent hybrid DNS forwarding in every account |
| **Prefix lists, IPAM pools** | Central management of IP ranges |
| **Capacity Reservations, Dedicated Hosts** | Use reserved capacity from other accounts |
| **License Manager configurations, Aurora clusters (for cloning), Network Firewall policies, ...** | Avoid duplicating setup |

**VPC sharing** is worth knowing well. Participants see and use the shared subnets but cannot
change the VPC, route tables or NACLs; each participant still owns and pays for what it launches.
It reduces the number of VPCs, peering connections and NAT gateways, and keeps network design in
one team's hands.

```question
id: org-vpc-sharing
prompt: >-
  A central network team wants to own all VPCs, route tables and NAT gateways, while application
  teams in their own accounts launch EC2 instances and RDS databases into those networks. What is
  the MOST operationally efficient design?
choices:
  - text: Share the application subnets from the network account with AWS RAM (VPC sharing)
    correct: true
  - text: Create a VPC in each application account and peer it with the network account
    why: More VPCs, more peering and more NAT gateways for the teams to manage.
  - text: Give application teams IAM users in the network account
    why: Breaks account isolation and mixes ownership and billing.
  - text: Use a single AWS account for all teams
    why: Loses the security and billing separation of accounts.
explanation: VPC sharing keeps network control central while each team launches and pays for its own resources in shared subnets.
```

## Self-service with guardrails: Service Catalog and StackSets

- **AWS Service Catalog** lets an administrator publish **portfolios** of approved **products**
  (CloudFormation templates or Terraform configurations): "a compliant S3 bucket", "a standard
  three-tier environment". Users launch them from a catalogue. A **launch constraint** makes
  Service Catalog use a specific IAM role, so end users need permission to launch the product
  but not to create the underlying resources themselves. Portfolios can be shared across accounts.
- **CloudFormation StackSets** deploy the same stack to many accounts and Regions. With
  Organizations integration, StackSets can deploy automatically to every new account in an OU —
  handy for baseline roles, Config rules or alarms.

```reflect
prompt: A team wants every new account to have the same security baseline from day one. Compare doing it with Control Tower's Account Factory versus a StackSet attached to an OU.
answer: Account Factory vends the account itself into the landing zone — correct OU, Identity Center access, organization-wide CloudTrail and Config, and the controls enabled on that OU — and Control Tower keeps checking for drift. A service-managed StackSet attached to an OU deploys extra resources (roles, alarms, Config rules) to every account that joins the OU. They complement each other. Control Tower governs the account and its controls, and StackSets add further standard resources.
```
