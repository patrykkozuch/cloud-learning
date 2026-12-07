---
title: Automating operations
minutes: 35
objectives:
  - Operate fleets of servers without SSH or bastion hosts using Systems Manager
  - Deploy repeatable, reviewable infrastructure with CloudFormation and StackSets
  - Respond to events automatically with EventBridge, Lambda and Automation runbooks
  - Choose a deployment service and strategy for an application
key_points:
  - Session Manager gives shell access without SSH keys, inbound ports or bastions, controlled by IAM and logged; Run Command and Patch Manager operate whole fleets
  - Automation runbooks perform common operations and remediate Config findings; Parameter Store holds configuration
  - CloudFormation change sets preview changes, drift detection finds manual changes, DeletionPolicy keeps data, and StackSets deploy to many accounts and Regions
  - EventBridge routes service events, API calls recorded by CloudTrail, schedules and partner events to Lambda, Step Functions, Automation and other targets
  - Elastic Beanstalk runs web applications on managed EC2 environments, with rolling, immutable and blue/green deployments
pretest: [ssm-session-manager, cfn-stacksets-org]
---

## AWS Systems Manager

**Systems Manager** operates servers — EC2 instances, on-premises servers and VMs in other
clouds — through the **SSM Agent**, which comes with most AWS-provided AMIs. An instance needs
permission to talk to Systems Manager (the `AmazonSSMManagedInstanceCore` policy in its instance
profile, or the account-wide **Default Host Management Configuration**) and a network path:
internet access, or **VPC interface endpoints** for `ssm`, `ssmmessages` and `ec2messages` in
private subnets.

- **Session Manager** opens a shell or port forwarding session from the console or CLI **without
  SSH keys, inbound ports or bastion hosts**. IAM decides who can connect to which instances, and
  sessions can be logged to S3 or CloudWatch Logs.
- **Run Command** runs a script or command document on many instances at once — selected by tags
  — with rate controls and error thresholds.
- **Patch Manager** patches operating systems and applications according to **patch baselines**,
  during **maintenance windows**, and reports compliance.
- **State Manager** keeps instances in a defined state (agent installed, settings applied);
  **Inventory** collects installed software; **Fleet Manager** manages servers from the console.
- **Automation** runs **runbooks** — AWS-provided, such as restarting an instance or creating an
  AMI, or your own — with approval steps, across accounts and Regions. EventBridge rules, alarms
  and AWS Config remediation can start them.
- **Parameter Store** holds configuration and secrets (`SecureString`, encrypted with KMS) in a
  hierarchy, for free in the standard tier (see *Data protection*).
- **OpsCenter** collects operational issues as **OpsItems**, from alarms or EventBridge events,
  with the context and runbooks to fix them.

```question
id: ssm-patch-fleet
prompt: >-
  A company runs 600 Windows and Linux instances in several accounts. Today, administrators sign
  in to each instance to install patches, and nobody knows which instances are missing critical
  patches. How can the company patch the fleet on a schedule and report compliance with the LEAST
  operational effort?
choices:
  - text: Use Systems Manager Patch Manager with patch baselines and maintenance windows
    correct: true
  - text: Rebuild all instances from a new AMI every night
    why: Replaces patching with a much bigger operational change.
  - text: Write a Lambda function that connects to each instance over SSH and installs patches
    why: Custom code, open SSH access, and no compliance reporting.
  - text: Use Amazon Inspector to install missing patches
    why: Inspector finds missing patches and vulnerabilities; it doesn't install them.
explanation: >-
  Patch Manager applies the approved patches in each window and reports which instances are
  compliant; Quick Setup patch policies can roll it out across accounts.
```

## Infrastructure as code with CloudFormation

**AWS CloudFormation** creates and updates **stacks** of resources from a **template** (YAML or
JSON) with sections for **Parameters**, **Mappings**, **Conditions**, **Resources** — the only
required one — and **Outputs**. You describe the result; CloudFormation works out the order,
and **rolls back** the stack if a create or update fails.

Safety features you'll meet on the exam:

- **Change sets** show what an update will add, modify or **replace** before you run it.
- **Drift detection** finds resources changed outside CloudFormation.
- **DeletionPolicy** `Retain` keeps a resource when the stack is deleted; `Snapshot` takes a final
  snapshot of RDS databases, EBS volumes, ElastiCache, Redshift and Neptune clusters.
  **UpdateReplacePolicy** does the same when an update replaces the resource.
- **Stack policies** protect critical resources from updates; **termination protection** stops the
  stack from being deleted.
- **Rollback triggers** roll an update back if a CloudWatch alarm fires during or shortly after
  it.
- A **CreationPolicy** with `cfn-signal` makes CloudFormation wait until instance bootstrapping
  reports success.

To reuse and share: **nested stacks** reuse a component template inside a stack; **exported
outputs** let independent stacks reference each other (`Fn::ImportValue`); **custom resources**
run a Lambda function for anything CloudFormation can't do natively. **StackSets** deploy a stack
to **many accounts and Regions** — with service-managed permissions, automatically to every new
account in an organizational unit. The **AWS CDK** defines infrastructure in TypeScript, Python,
Java, C# or Go and generates CloudFormation; **AWS SAM** adds shorthand for serverless
applications.

```question
id: cfn-retain-database
prompt: >-
  A team deploys a test environment, including an RDS database, with CloudFormation and deletes the
  stack every Friday. Twice, they needed data from a deleted environment. What is the simplest way
  to keep the data while still deleting the stack?
choices:
  - text: Set DeletionPolicy to Snapshot on the database resource
    correct: true
  - text: Turn on termination protection for the stack
    why: Prevents deleting the stack at all, which the team still wants to do.
  - text: Add a stack policy that denies updates to the database
    why: Stack policies protect against updates, not stack deletion.
  - text: Run drift detection before each deletion
    why: Drift detection finds manual changes; it doesn't keep data.
explanation: >-
  With DeletionPolicy Snapshot, CloudFormation takes a final snapshot when it deletes the database,
  from which the team can restore it later.
```

## Event-driven operations

**Amazon EventBridge** matches **events** with **rules** and sends them to **targets** — Lambda,
Step Functions, SNS, SQS, Systems Manager Automation or Run Command, ECS tasks, API destinations.
Events come from AWS services (an EC2 instance changed state, a GuardDuty finding, a Config rule
became noncompliant, an AWS Health event, a CloudWatch alarm changed state), from **API calls
recorded by CloudTrail**, from SaaS partners and from your applications. **EventBridge Scheduler**
runs targets on one-time or recurring schedules, with time zones.

```mermaid
flowchart LR
  ct[API call recorded by CloudTrail:<br/>StopLogging] --> rule{EventBridge rule}
  health[AWS Health:<br/>instance retirement] --> rule2{EventBridge rule}
  rule --> fn[Lambda: start logging again]
  rule --> sns[SNS: alert security]
  rule2 --> auto[Automation runbook:<br/>stop and start the instance]
```

Typical automations: turn CloudTrail logging back on and alert when someone stops it; isolate an
instance when GuardDuty reports crypto mining; tag new resources with their creator; stop
development instances every evening with a schedule. Prefer **preventing** what you can (an SCP
that denies `cloudtrail:StopLogging`) and automating the response to the rest.

```card
id: c-eventbridge-ops
front: How do you react automatically to something happening in an AWS account?
back: An EventBridge rule that matches the event — a service event (EC2 state change, GuardDuty finding, Config compliance change, AWS Health), an API call recorded by a CloudTrail trail, or a schedule — and targets Lambda, Step Functions, SNS or a Systems Manager Automation runbook.
```

## Deploying applications

| Need | Choose |
|---|---|
| Upload a web app's code and let AWS run EC2, Auto Scaling, a load balancer and monitoring, while keeping access to the instances | **Elastic Beanstalk** |
| Containers without managing servers | **ECS or EKS on Fargate** (see *Serverless*) |
| Repeatable infrastructure for anything | **CloudFormation**, the CDK or Terraform |
| Let teams launch only approved, preconfigured stacks | **Service Catalog** |
| Patched, hardened AMIs and container images built and copied to Regions on a schedule | **EC2 Image Builder** |
| Build, test and deploy pipelines | **CodePipeline**, CodeBuild and CodeDeploy |

**Elastic Beanstalk** deployment policies trade speed against risk: **all at once** (fastest,
with downtime), **rolling** (batches, with reduced capacity), **rolling with an additional batch**
(keeps full capacity), **immutable** (a new Auto Scaling group; the safest rollback), and
**traffic splitting** (canary testing). For **blue/green**, deploy a second environment and
**swap the environment URLs**. **CodeDeploy** deploys to EC2, on-premises servers, Lambda and ECS,
in place or blue/green, shifting Lambda and ECS traffic gradually (canary or linear) with
automatic rollback on alarms.

:::exam
"No SSH keys, no open ports, no bastion" means **Session Manager**. "Many accounts and Regions"
with CloudFormation means **StackSets**. "Keep the database when the stack is deleted" means
**DeletionPolicy**. "Deploy without reducing capacity, with quick rollback" means **immutable** or
**blue/green**.
:::

```card
id: c-cfn-safety
front: Which CloudFormation features protect production stacks?
back: Change sets (preview what an update replaces), drift detection (find manual changes), DeletionPolicy and UpdateReplacePolicy Retain or Snapshot (keep data), stack policies (block updates to critical resources), termination protection, and rollback triggers on CloudWatch alarms.
```

```reflect
prompt: >-
  A company's 30 accounts each need the same baseline: a CloudTrail trail, an AWS Config recorder
  with a set of rules, a patching schedule for all instances, and an alarm when anyone uses the
  root user. New accounts are created every month. How would you deploy and keep this baseline
  without signing in to each account?
answer: >-
  Use Organizations-wide features where they exist: an organization trail, Config conformance packs
  deployed to the organization, and Systems Manager Quick Setup patch policies for the OUs. Deploy
  the remaining pieces — the root-usage metric filter, alarm and SNS topic, or EventBridge rules —
  with CloudFormation StackSets using service-managed permissions and automatic deployment, so new
  accounts get them as soon as they join the OU. Control Tower can do much of this as a landing
  zone.
```
