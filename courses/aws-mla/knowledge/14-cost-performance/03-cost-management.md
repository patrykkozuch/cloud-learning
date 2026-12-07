---
title: Managing and forecasting ML spend
minutes: 20
objectives:
  - Allocate ML costs to teams and projects with accounts, tags and cost categories
  - Track, forecast and alert on spend with Cost Explorer, Budgets and Cost Anomaly Detection
  - Choose Savings Plans, Reserved Instances, Spot and capacity reservations for each workload
  - Analyze detailed costs with data exports, Athena and QuickSight
key_points:
  - "Separate accounts give the clearest cost boundaries; tags must be activated as cost allocation tags before Cost Explorer can group by them"
  - "Budgets alert on actual or forecasted spend and can apply IAM policies or SCPs; Cost Anomaly Detection catches unusual spikes"
  - "SageMaker AI Savings Plans (up to 64%) cover SageMaker AI instance usage across families, sizes and Regions; EC2 Instance Savings Plans and Reserved Instances cover self-managed EC2"
  - "Managed Spot Training cuts training cost by up to 90%; real-time endpoints can't run on Spot"
  - "Commit to the steady baseline, not the peak; capacity reservations secure scarce GPUs but don't lower prices by themselves"
pretest: [cp-cost-allocation-tags, cp-sagemaker-savings-plans]
labs: [genai-usage-costs]
---

ML spend is lumpy: a tuning job, a forgotten GPU notebook or a viral feature can double a month's
bill. Managing it takes three things: knowing who spends what, noticing changes quickly, and
paying less for the usage that is predictable.

## Allocating cost

- **Accounts** per team or environment in AWS Organizations give the cleanest boundaries.
- **Tags** such as `team`, `project` and `environment` on training jobs, endpoints, buckets and
  notebooks. Activate them as **cost allocation tags** in the Billing console; they apply to
  costs from activation onward.
- **Enforce tags** at creation time with tag policies and with IAM or SCP conditions:

```json
{
  "Effect": "Deny",
  "Action": ["sagemaker:CreateTrainingJob", "sagemaker:CreateEndpoint"],
  "Resource": "*",
  "Condition": {"Null": {"aws:RequestTag/project": "true"}}
}
```

- **Bedrock** usage on shared models can't be tagged per call, but **application inference
  profiles** can: give each application its own tagged profile and its token costs show up
  under its tags.
- **Cost categories** map accounts and tags to business units for reporting.

## Tracking and alerting

| Tool | What it does |
|---|---|
| **AWS Cost Explorer** | Spend by service, account, tag and usage type; forecasts; Savings Plans recommendations |
| **AWS Budgets** | Alerts on actual or forecasted cost or usage; **budget actions** apply IAM policies or SCPs, or stop EC2 and RDS instances |
| **AWS Cost Anomaly Detection** | Learns normal spend per service, account, tag or cost category and alerts on unusual increases with likely root causes |
| **Data exports** (Cost and Usage Report) | Hourly line items with resource IDs and tags in S3, queried with Athena and visualized in QuickSight |
| **Cost Optimization Hub** and Compute Optimizer | Consolidated savings recommendations, including idle SageMaker AI endpoints |

```question
id: cp-q-require-tags
prompt: Every new training job and endpoint must carry a project tag so costs can be allocated, and untagged requests must fail. How can this be enforced?
choices:
  - text: An IAM policy or SCP that denies the create actions when aws:RequestTag/project is missing, with tag policies to standardize the values
    correct: true
  - text: A monthly report of untagged resources
    why: That finds problems after the costs are incurred.
  - text: Cost allocation tags alone
    why: Activation makes tags visible in billing; it doesn't require them.
  - text: An S3 bucket policy
explanation: Conditions on request tags block untagged resource creation at the source.
```

## Paying less for predictable usage

| Option | Covers | Maximum discount | Fits |
|---|---|---|---|
| On-Demand | Everything | None | New, variable or short-lived work |
| **SageMaker AI Savings Plans** (1 or 3 years) | SageMaker AI instance usage in any family, size, Region and component (notebooks, processing, training, inference) | Up to 64% | Steady SageMaker AI usage |
| **Compute Savings Plans** | EC2, Fargate and Lambda | Up to 66% | Self-managed compute that may change shape |
| **EC2 Instance Savings Plans** and Reserved Instances | One instance family in one Region (Reserved Instances: specific types) | Up to 72% | Steady self-managed fleets |
| **Spot** (Managed Spot Training, EC2 Spot) | Interruptible capacity | Up to 90% | Training with checkpoints, batch jobs |
| Capacity reservations (SageMaker training plans, EC2 Capacity Blocks for ML) | Guaranteed accelerators for a period | Not primarily a discount | Large training runs, launches |

Bedrock has its own options (batch, Flex, Reserved tier, Provisioned Throughput), covered in the
next lesson; Savings Plans don't apply to Bedrock token charges.

**Commit to the baseline, not the peak.** Savings Plans are an hourly spend commitment: unused
commitment is still billed. Cost Explorer recommends a commitment from recent usage; cover the
steady part and leave spikes On-Demand or on Spot.

```question
id: cp-q-commitment-size
prompt: A team's SageMaker AI usage runs at a steady $10,000 a month, with occasional months of up to $25,000 during tuning campaigns. How should it size a SageMaker AI Savings Plan?
choices:
  - text: Commit to about the steady baseline, guided by Cost Explorer's recommendation, and leave the peaks On-Demand
    correct: true
  - text: Commit to $25,000 a month to cover the peaks
    why: In normal months most of the commitment would be paid for and unused.
  - text: Commit nothing because usage varies
    why: The steady part would keep paying full price.
  - text: Move all usage to Spot
    why: Endpoints can't use Spot, and not all training tolerates interruptions.
explanation: Commitments are billed whether used or not, so they should match usage that is reliably there.
```

```card
id: cp-c-cost-tools
front: Cost Explorer, Budgets, Cost Anomaly Detection or data exports?
back: Cost Explorer - analyze and forecast spend by service, account and tag. Budgets - alerts and automatic actions on thresholds. Cost Anomaly Detection - ML alerts on unusual spend. Data exports (CUR) - detailed hourly line items for Athena and QuickSight.
```

```card
id: cp-c-commitments
front: Which commitment or pricing model fits which ML usage?
back: Steady SageMaker AI usage - SageMaker AI Savings Plans (up to 64%). Steady self-managed EC2 - EC2 Instance Savings Plans or Reserved Instances (up to 72%) or Compute Savings Plans (up to 66%, flexible). Interruptible training and batch - Spot (up to 90%). Guaranteed GPUs - capacity reservations such as training plans.
```

```reflect
prompt: "Your ML platform serves 12 teams in one shared account. Leadership wants monthly cost per team, early warning of overruns, and lower prices for steady usage. What would you set up?"
answer: "Require team and project tags on SageMaker AI resources through an SCP or IAM condition, activate them as cost allocation tags, and give each team's generative AI applications their own tagged application inference profiles. Create a cost category per team, a budget per team with forecast alerts at 80% and 100%, and Cost Anomaly Detection monitors per tag. Export the Cost and Usage Report to S3 for a QuickSight dashboard. Buy a SageMaker AI Savings Plan sized to the steady baseline recommended by Cost Explorer, and plan to move teams into separate accounts for cleaner boundaries."
```
