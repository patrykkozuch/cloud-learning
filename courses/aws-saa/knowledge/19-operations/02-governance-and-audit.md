---
title: Auditing and governance
minutes: 35
objectives:
  - Record, keep and investigate API activity with CloudTrail
  - Track configuration history and compliance with AWS Config, and fix problems automatically
  - Use Trusted Advisor, AWS Health and Service Quotas to stay ahead of problems
  - Keep resources organized and consistent across accounts with tags and tag policies
key_points:
  - CloudTrail event history keeps 90 days of management events for free; a trail stores events in S3 for as long as you want, optionally in CloudWatch Logs too
  - Data events (S3 objects, Lambda invocations, DynamoDB items) are high-volume and must be turned on; an organization trail records every account; log file validation proves the files are intact
  - AWS Config records each resource's configuration history and evaluates rules; conformance packs bundle rules and remediation runs Systems Manager Automation
  - CloudTrail answers who did what and when; Config answers what a resource looked like and whether it complies; CloudWatch answers how it performs
  - Trusted Advisor checks cost, performance, security, fault tolerance and quotas; AWS Health reports AWS events that affect your resources
pretest: [cloudtrail-who-deleted, config-compliance-history]
labs: [observability]
---

## CloudTrail: who did what, when, from where

**AWS CloudTrail** records API calls — from the console, CLI, SDKs and AWS services — as
**events**: who made the call (user, role, federated identity), when, from which IP address, with
which parameters, and whether it succeeded. There are three kinds:

| Event type | Examples | Recorded |
|---|---|---|
| **Management events** (control plane) | `RunInstances`, `CreateBucket`, `PutBucketPolicy`, `AttachRolePolicy`, `ConsoleLogin` | By default |
| **Data events** (data plane) | S3 `GetObject` and `PutObject`, Lambda `Invoke`, DynamoDB item reads and writes | Only if you turn them on (high volume, extra cost) |
| **Insights events** | An unusual burst of `TerminateInstances` calls or access-denied errors | Only if you turn them on |

**Event history** shows the last **90 days** of management events in each Region, for free,
without any setup. To keep events longer, analyze them or react to them, create a **trail**: it
delivers log files to an **S3 bucket** (typically within about 5 minutes) and can also send them
to **CloudWatch Logs**, where metric filters and alarms catch events such as root sign-ins or
changes to security groups. EventBridge rules can react to API calls once a trail is logging.

Make the record trustworthy:

- **Multi-Region trail**: records every Region, including ones you don't use — where an attacker
  might start resources.
- **Organization trail**: created in the management account (or by a delegated administrator), it
  records every account in the organization; member accounts can see it but not change or delete
  it. Send it to a bucket in a separate **log archive account**, as Control Tower does.
- **Log file validation**: CloudTrail writes a signed **digest file** every hour with the hashes
  of the log files, so you can prove later that none was changed or deleted.
- **Encryption** with a KMS key, **S3 Object Lock** or a restrictive bucket policy, and SCPs that
  deny `cloudtrail:StopLogging` and `DeleteTrail`.

To search a year of events, query the trail's files in S3 with **Athena**. CloudTrail Lake, a
managed event store with SQL queries, has been closed to new customers since May 31, 2026.

```question
id: cloudtrail-s3-downloads
domain: secure
prompt: >-
  After a data leak, investigators need to know which IAM principals downloaded objects from a
  confidential S3 bucket in the future, and when. CloudTrail records management events in every
  Region. What should a solutions architect add?
choices:
  - text: CloudTrail data events for the bucket's objects
    correct: true
  - text: S3 server access logging only
    why: Server access logs are delivered on a best-effort basis, so an investigation can't rely on them being complete.
  - text: CloudTrail Insights events
    why: Insights detects unusual call rates; it doesn't record each download.
  - text: VPC Flow Logs for the subnets
    why: Flow logs show IP traffic, not S3 objects or IAM principals.
explanation: >-
  GetObject is a data event: turn on data events for that bucket (advanced event selectors can
  narrow them to it, to limit volume and cost).
```

## AWS Config: what did it look like, and does it comply?

**AWS Config** records the **configuration** of supported resources each time it changes — or
once a day, with **periodic recording** — as **configuration items**, and keeps their **history**
and **relationships**: which instances use this security group, which volumes are attached to that
instance. Its timeline shows, for a resource, each change and the CloudTrail event that made it.

**Config rules** evaluate resources when they change or on a schedule:

- **AWS managed rules** — hundreds, such as `s3-bucket-public-read-prohibited`,
  `encrypted-volumes`, `restricted-ssh`, `required-tags` or `cloudtrail-enabled`.
- **Custom rules**, written in Guard (a policy language) or as a Lambda function.
- **Conformance packs** bundle rules and remediation actions as one template — samples exist for
  CIS, PCI DSS, HIPAA and others — and deploy them to every account of an organization.
- **Remediation** runs a Systems Manager **Automation** runbook on noncompliant resources,
  manually or automatically: remove the `0.0.0.0/0` rule, turn on bucket encryption.
- **Aggregators** collect configuration and compliance from many accounts and Regions into one
  view.

Config is **detective**: it reports — and can fix — a problem *after* the change. To stop the
change, use SCPs and IAM (**preventive**); to check templates before deployment, use
CloudFormation Hooks or Control Tower's **proactive** controls.

```question
id: config-auto-remediate-ssh
domain: secure
prompt: >-
  A company requires that no security group allow SSH from 0.0.0.0/0. Developers keep adding such
  rules in test accounts. The security team wants any such rule removed automatically within
  minutes, with a record of each occurrence. What should a solutions architect do?
choices:
  - text: Use the AWS Config managed rule restricted-ssh with automatic remediation by a Systems Manager Automation runbook
    correct: true
  - text: Run a nightly Lambda function that scans all security groups
    why: Leaves the rule open for up to a day, with custom code to maintain.
  - text: Turn on CloudTrail Insights
    why: Insights detects unusual call volumes, not noncompliant rules.
  - text: Enable Amazon Inspector on the instances
    why: Inspector scans for vulnerabilities; it doesn't remove security group rules.
explanation: >-
  The rule evaluates each change to a security group, and remediation removes the offending rule;
  Config keeps the compliance history as the record.
```

| Question | Service |
|---|---|
| Who deleted the bucket policy, and from which IP? | **CloudTrail** |
| What did this security group look like last Tuesday? Is it compliant? | **AWS Config** |
| Is the instance's CPU high right now? | **CloudWatch** |
| Are we near a quota, or paying for idle resources? | **Trusted Advisor**, **Service Quotas** |
| Is an AWS problem affecting our resources? | **AWS Health** |

```card
id: c-trail-config-cloudwatch
front: CloudTrail, Config or CloudWatch?
back: CloudTrail — who did what, when, from where (API activity). Config — what a resource's configuration was over time and whether it complies with rules. CloudWatch — how resources and applications perform (metrics, logs, alarms).
```

## Staying ahead of problems

**AWS Trusted Advisor** checks your accounts against best practices in six categories: **cost
optimization** (idle load balancers, underused instances), **performance**, **security** (open
ports, MFA on the root user, public buckets), **fault tolerance** (single-AZ databases, missing
backups), **service limits** and **operational excellence**. Every account gets the core security
checks and the service limit checks; Business Support and higher plans get all checks, an API, and
a view across the organization.

**AWS Health** reports AWS events that affect *your* resources: scheduled maintenance, instance
retirements, expiring certificates, or an issue with a service in your Region. The **AWS Health
Dashboard** shows them; **EventBridge** receives them, so you can automate the response — notify
the owners of an instance scheduled for retirement, or stop it and start it again on new hardware
before the deadline. An organizational view collects events from every account.

**Service Quotas** shows each quota and its usage, requests increases, alarms through CloudWatch
when usage nears a quota, and applies **quota request templates** to new accounts in an
organization. Check quotas in the Region you'd fail over to, as the resilience module explains.

The **AWS Well-Architected Tool** reviews a workload against the framework's pillars and lenses,
records the risks found and tracks an improvement plan through milestones.

:::exam
AWS Audit Manager (evidence collection for audits) may appear in older questions; it has been
closed to new customers since April 30, 2026. AWS Config conformance packs and Security Hub CSPM
standards cover most compliance checks.
:::

## Keeping resources organized

**Tags** drive cost allocation, attribute-based access control and automation, so they must be
consistent. **Tag policies** in AWS Organizations define the allowed keys, their capitalization
and allowed values, and can block noncompliant tagging on specified resource types; an SCP with an
`aws:RequestTag` condition can require a tag when a resource is created, and the Config rule
`required-tags` reports resources that lack one. **Tag Editor** finds and tags resources across
Regions in bulk, **Resource Groups** group them by tags or CloudFormation stack, and **AWS
Resource Explorer** searches resources across Regions and accounts. **AWS License Manager**
tracks software licenses (Windows Server, SQL Server, Oracle) and can stop launches that would
exceed them.

```reflect
prompt: >-
  An auditor asks you to prove three things for the last year: who changed IAM policies in any
  account, that every S3 bucket was encrypted the whole time, and that nobody tampered with the
  evidence. How would you set this up across 40 accounts?
answer: >-
  An organization trail with multi-Region recording and log file validation, delivering to an
  encrypted, Object Lock–protected bucket in a log archive account that only security can read;
  query a year of events with Athena (filter on iam.amazonaws.com write events). AWS Config in
  every account and Region with an organization conformance pack containing the bucket encryption
  rule, and an aggregator in the audit account for one view of compliance history. Digest files
  prove the log files are complete, and SCPs stop anyone from turning off CloudTrail or Config.
```
