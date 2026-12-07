---
title: Seeing and controlling costs
minutes: 30
objectives:
  - Explore, forecast and break down costs with Cost Explorer, cost allocation tags and cost categories
  - Deliver detailed billing data for analysis with Data Exports
  - Get warned in time with AWS Budgets and Cost Anomaly Detection, and stop runaway spending with budget actions
  - Find savings with Cost Optimization Hub, Compute Optimizer and Trusted Advisor
key_points:
  - Cost allocation tags must be activated in the management account before they appear in Cost Explorer, budgets and reports
  - Cost Explorer shows and forecasts costs and recommends Savings Plans and Reserved Instances; Data Exports deliver line-item billing data (CUR 2.0) to S3 for Athena or QuickSight
  - AWS Budgets alerts on actual or forecasted cost, usage, and commitment utilization or coverage, and budget actions can apply IAM policies or SCPs or stop instances
  - Cost Anomaly Detection uses machine learning to flag unusual spend and alerts immediately through SNS or in daily or weekly summaries
  - Consolidated billing pools usage across an organization's accounts for volume discounts and shares Savings Plans and Reserved Instances
pretest: [budget-forecast-alert, cost-allocation-tags]
labs: [cost-visibility]
---

## Where does the money go?

Cost optimization starts with **visibility**: you can't reduce what you can't attribute. The AWS
Billing and Cost Management console brings the tools together.

- **AWS Cost Explorer** graphs costs and usage by service, account, Region, usage type, tag or
  cost category, at daily or monthly granularity, and **forecasts** the coming months. It also
  shows **Savings Plans and Reserved Instance recommendations**, plus their **utilization** (how
  much of a commitment you use) and **coverage** (how much of your usage a commitment covers).
- **Cost allocation tags** attribute costs to teams, projects or environments. **User-defined
  tags** (such as `CostCenter`) and **AWS-generated tags** (such as `aws:createdBy`) must be
  **activated** in the Billing console of the management account before they appear in Cost
  Explorer, budgets and reports — consistent tagging, enforced with tag policies, makes them
  reliable.
- **Cost categories** group costs with rules — accounts, tags, services — into business views such
  as "Team A" or "Shared platform", and can split shared costs between them.
- **Data Exports** deliver detailed billing data — the **Cost and Usage Report (CUR 2.0)**, with a
  line for each resource and hour if you like — to an S3 bucket, ready for **Athena** queries or
  **QuickSight** dashboards. Use it when Cost Explorer's views aren't detailed or flexible enough.
- **AWS Pricing Calculator** estimates the cost of an architecture before you build it.

In AWS Organizations, **consolidated billing** gives one bill for all accounts, **pools usage**
for volume pricing tiers (such as S3 storage), and **shares Savings Plans and Reserved Instance
discounts** across accounts — unless the management account turns sharing off.

```question
id: cur-athena-analysis
prompt: >-
  A finance team needs hourly, per-resource cost data for all 120 accounts of an organization, to
  join with internal project data in SQL. Cost Explorer's views are not detailed enough. What
  should a solutions architect set up?
choices:
  - text: A Data Exports export of the Cost and Usage Report (CUR 2.0) to S3, queried with Athena
    correct: true
  - text: Cost Explorer reports downloaded as CSV every month
    why: Monthly downloads by hand, at Cost Explorer's level of detail.
  - text: AWS Budgets reports sent by email
    why: Budget reports summarize budgets; they don't contain line items.
  - text: CloudWatch billing metrics
    why: Estimated charges by service, not per resource and hour.
explanation: >-
  CUR 2.0 contains a line per resource, usage type and hour, delivered to S3 (for example as
  Parquet), where Athena can query and join it.
```

## Getting warned in time

**AWS Budgets** sets a target and alerts — by email, SNS or Amazon Q Developer in chat
applications — when **actual** or **forecasted** values cross a threshold. Budgets can track
**cost**, **usage** (such as EC2 hours or GB of S3), and the **utilization** or **coverage** of
Savings Plans and Reserved Instances, filtered by account, service, tag, Region or cost category.
**Budget actions** respond automatically, or after approval: **apply an IAM policy** or an **SCP**
that stops new resources, or **stop EC2 or RDS instances** through Systems Manager.

**AWS Cost Anomaly Detection** learns each service's, account's or cost category's normal spend
with machine learning and flags **anomalies** — a test cluster left running, a runaway Lambda
loop — with their root cause. **Immediate** alerts go to an **SNS topic**; daily or weekly
summaries can go to email. Thresholds in dollars and percent keep alerts meaningful. It is free.

For a quick account-wide signal, CloudWatch also has an **EstimatedCharges** billing metric (in
us-east-1, after you turn on billing alerts) that you can alarm on, but budgets are more flexible.

```question
id: budget-action-scp
prompt: >-
  Development accounts in an organization sometimes run expensive resources over weekends. When an
  account's monthly spend passes its budget, the company wants new resource creation in that
  account blocked automatically until a manager reviews it. What should a solutions architect
  configure?
choices:
  - text: A budget per account with a budget action that applies a restrictive SCP to the account when actual spend passes the budget
    correct: true
  - text: A Cost Explorer report reviewed every Monday
    why: The spending continues all weekend.
  - text: Cost Anomaly Detection with email summaries
    why: Detects and reports, but blocks nothing.
  - text: A CloudWatch alarm on CPUUtilization in each account
    why: CPU says nothing about spend.
explanation: >-
  Budget actions can apply IAM policies or SCPs, or stop instances, automatically or after
  approval, when a budget threshold is crossed.
```

## Finding savings

- **AWS Compute Optimizer** analyzes utilization and recommends right-sized EC2 instances, Auto
  Scaling groups, EBS volumes, Lambda memory sizes, ECS services on Fargate, and RDS instances —
  including moves to Graviton.
- **AWS Trusted Advisor** cost checks find idle load balancers, unassociated Elastic IP addresses,
  underused EBS volumes and EC2 instances, and commitment opportunities.
- **Cost Optimization Hub** collects these recommendations — right-sizing, idle resources,
  Graviton, Savings Plans and Reserved Instances — across the accounts and Regions of an
  organization, deduplicates them and ranks them by estimated savings.

:::exam
"Alert when we're *forecasted* to exceed" means **AWS Budgets**. "Unusual spend, root cause,
machine learning" means **Cost Anomaly Detection**. "Detailed line items in SQL" means **CUR 2.0
in S3 with Athena**. "Which instances are oversized" means **Compute Optimizer**. "Costs by team"
means **cost allocation tags** — activated in the management account.
:::

```card
id: c-cost-tools
front: Cost Explorer, Budgets, Cost Anomaly Detection or Data Exports?
back: Cost Explorer — explore, break down and forecast costs; commitment recommendations, utilization and coverage. Budgets — targets with actual or forecasted alerts and automatic actions. Cost Anomaly Detection — machine learning flags unusual spend and its root cause. Data Exports — line-item billing data (CUR 2.0) in S3 for Athena or QuickSight.
```

```reflect
prompt: >-
  A company of eight product teams shares 25 AWS accounts. Finance wants each team's monthly cost,
  including its share of a central networking account, a warning before any team overspends, and
  a way to catch mistakes such as a forgotten GPU cluster within a day. How would you set this up?
answer: >-
  Enforce a CostCenter tag with tag policies (and SCPs on creation), activate it as a cost
  allocation tag, and define cost categories per team that combine account and tag rules and split
  the networking account's costs, for example in proportion to usage. Create a budget per team on
  its cost category with forecasted and actual alerts to the team and finance. Turn on Cost Anomaly
  Detection with immediate SNS alerts for large anomalies. Export CUR 2.0 to S3 for detailed
  Athena or QuickSight reports.
```
