---
title: Threat detection and security posture
minutes: 25
objectives:
  - Detect threats with GuardDuty and respond to findings automatically
  - Find software vulnerabilities with Inspector and sensitive data with Macie
  - Check security posture and prioritize findings across accounts with Security Hub, and investigate with Detective
key_points:
  - GuardDuty finds threats in CloudTrail events, VPC Flow Logs and DNS logs without agents, and adds protection plans for S3, EKS, runtime, malware, RDS and Lambda
  - Inspector continuously scans EC2 instances, container images and Lambda functions for known vulnerabilities
  - Macie discovers sensitive data such as personal information in S3
  - Security Hub CSPM checks resources against standards; Security Hub correlates findings to prioritize the real risks
  - Detective helps investigate a finding's root cause; EventBridge routes findings to automated responses
pretest: [gd-crypto-mining, macie-pii]
---

## Amazon GuardDuty

GuardDuty is a threat detection service. Turn it on and it analyzes, with threat intelligence and
machine learning, data it collects itself — you don't need to enable the logs or install agents:

- **CloudTrail management events** — for example, API calls from a known malicious IP address,
  or credentials of an instance role used from outside AWS;
- **VPC Flow Logs** — for example, an instance talking to a command-and-control server or mining
  cryptocurrency;
- **DNS query logs** — for example, lookups of domains used for data exfiltration.

**Protection plans** add more sources: **S3 Protection** (object-level API activity), **EKS
Protection** (Kubernetes audit logs), **Runtime Monitoring** (operating-system activity on EC2,
ECS including Fargate, and EKS), **Malware Protection** for EBS volumes and for new S3 objects,
**RDS Protection** (suspicious database logins) and **Lambda Protection** (network activity).
**Extended Threat Detection** correlates many signals into one critical **attack sequence**
finding, mapped to MITRE ATT&CK tactics.

In an organization, a **delegated administrator** account turns GuardDuty on for every account,
including new ones, and sees all findings.

```mermaid
flowchart LR
  gd[GuardDuty finding] --> eb[EventBridge rule]
  eb --> sns[SNS: notify the security team]
  eb --> auto[Lambda or SSM Automation:<br/>isolate the instance, snapshot its volumes,<br/>revoke the credentials]
```

Findings are sent to **EventBridge**, so a rule can start an automated response: replace an
instance's security groups with an isolation group, snapshot its volumes for forensics, or
disable compromised access keys.

```question
id: gd-auto-isolate
prompt: >-
  A security team wants any EC2 instance that GuardDuty reports as communicating with a known
  command-and-control server to be isolated within minutes, day or night. What should a solutions
  architect implement?
choices:
  - text: An EventBridge rule for that GuardDuty finding type that invokes a Lambda function, which replaces the instance's security groups with an isolation security group
    correct: true
  - text: A daily export of GuardDuty findings to S3 reviewed by the team
    why: A daily review is far slower than minutes.
  - text: Network ACL rules that block all outbound traffic from every subnet
    why: Stops every workload, not just the compromised instance.
  - text: Amazon Inspector scans on the instance
    why: Inspector finds vulnerabilities; it doesn't respond to active threats.
explanation: >-
  GuardDuty publishes findings to EventBridge, whose rules can trigger Lambda, Step Functions or
  Systems Manager Automation to contain the threat automatically.
```

## Amazon Inspector

Inspector continuously scans for **software vulnerabilities** (CVEs) and unintended network
exposure:

- **EC2 instances** — through the Systems Manager agent, or agentless by scanning EBS snapshots;
- **container images** in Amazon ECR, when pushed and again whenever new CVEs are published;
- **Lambda functions** — their packages and, with code scanning, their own code.

Each finding gets a risk score adjusted to your environment, such as whether the instance is
reachable from the internet.

## Amazon Macie

Macie discovers **sensitive data in S3** — names, addresses, credit card and passport numbers,
credentials — with managed and custom data identifiers. It also inventories buckets and reports
those that are public, unencrypted or shared with other accounts. **Automated sensitive data
discovery** samples objects across all buckets continuously, at lower cost than scanning
everything.

## Security Hub and Detective

**AWS Security Hub CSPM** (cloud security posture management) runs automated checks, backed by
AWS Config, against standards such as the **AWS Foundational Security Best Practices**, the **CIS
AWS Foundations Benchmark**, PCI DSS and NIST SP 800-53. It collects findings in a standard format
from GuardDuty, Inspector, Macie, Firewall Manager, IAM Access Analyzer and partner tools, and
aggregates them from every account and Region into one place.

**AWS Security Hub** (generally available since December 2025) builds on these signals: it
correlates findings from GuardDuty, Inspector and Security Hub CSPM in near real time to show
which risks combine into real **exposures** — for example, a vulnerable instance that is reachable
from the internet and has a powerful role — so teams fix those first.

**Amazon Detective** helps **investigate**: it builds a behavior graph from CloudTrail, VPC Flow
Logs, GuardDuty findings and EKS audit logs, so an analyst can see what a suspicious role or IP
address did before and after a finding.

| Question | Service |
|---|---|
| Is someone attacking or misusing my accounts or workloads right now? | **GuardDuty** |
| Which instances, images and functions have known vulnerabilities? | **Inspector** |
| Where is personal or sensitive data stored in S3? | **Macie** |
| Do my resources follow security best practices? One view of all findings? | **Security Hub CSPM** |
| Which risks matter most, given everything detected? | **Security Hub** |
| What exactly happened, and what else did this principal do? | **Detective** |
| Which resources are shared outside my organization? | **IAM Access Analyzer** |
| Who made this API call? | **CloudTrail** (see *Operations*) |

```card
id: c-detection-services
front: GuardDuty, Inspector, Macie, Security Hub or Detective?
back: GuardDuty — threats from activity (CloudTrail, flow logs, DNS, runtime). Inspector — known vulnerabilities in EC2, ECR images and Lambda. Macie — sensitive data in S3. Security Hub CSPM — best-practice checks and all findings in one place; Security Hub — correlated, prioritized risks. Detective — investigation of a finding's root cause.
```

```reflect
prompt: A company with 60 accounts wants threat detection, vulnerability scanning and best-practice checks everywhere, including accounts created next year, with one team reviewing everything. How would you set it up?
answer: >-
  Use AWS Organizations with a dedicated security tooling account as the delegated administrator
  for GuardDuty, Inspector, Macie and Security Hub. Turn on auto-enable so new accounts are
  covered automatically, and aggregate findings from all Regions into one home Region in Security
  Hub. Route high-severity findings through EventBridge to the team's ticketing and paging tools,
  and to automated responses for well-understood cases. Control Tower can set up the security
  accounts and guardrails as part of the landing zone.
```
