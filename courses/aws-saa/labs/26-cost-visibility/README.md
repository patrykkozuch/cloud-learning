# Get warned before the bill arrives

Last month the orders team's AWS bill doubled. A test cluster of large GPU instances ran for three
weeks, and the first sign was the invoice. The team tags everything it owns with
`CostCenter = orders`, and its share of the bill should stay around **$2,000 a month**. Finance
wants to hear about trouble while there is still time to act — and, if spending runs away at
night, something should stop it without waiting for a person.

Build the cost alerts in `alerts.tf`. `app.tf` has the developers' role `saa-developers`, the
guardrail policy `saa-deny-expensive-launches` (which denies launching anything but small t3 and
t4g instances), and the role `saa-budgets-actions`, which AWS Budgets can assume to attach that
policy to the developers' role and do nothing else.

```mermaid
flowchart LR
  bill[Costs tagged<br/>CostCenter = orders] --> budget[Budget<br/>saa-orders-monthly<br/>$2,000 a month]
  budget -->|forecast above 80%| topic[SNS topic<br/>saa-cost-alerts]
  budget -->|actual above 100%| topic & mail[finops@example.com]
  budget -->|actual above 120%| action[Budget action:<br/>attach saa-deny-expensive-launches<br/>to saa-developers]
  action --> topic
  monitor[Anomaly monitor<br/>saa-services] -->|at least $100 and 20%| topic
```

**Requirements**

1. An SNS topic `saa-cost-alerts` that **AWS Budgets** and **Cost Anomaly Detection** may publish
   to — on behalf of this account only.
2. A **monthly cost budget** `saa-orders-monthly` of **2,000 USD** that counts only costs tagged
   `CostCenter = orders`.
3. The budget alerts the topic when the month's **forecast** goes above **80%** of the budget, and
   both the topic and `finops@example.com` when **actual** spend goes above **100%**.
4. When actual spend goes above **120%**, a **budget action** attaches
   `saa-deny-expensive-launches` to `saa-developers` **automatically**, runs as
   `saa-budgets-actions`, and tells the topic.
5. A **cost anomaly monitor** `saa-services` watches spending **by AWS service**, and an alert
   subscription sends anomalies of **at least $100 and at least 20%** to the topic **immediately**.

Click **Init**, **Apply** and **Run checks**. Each check's hint helps when it fails.

:::note About the emulator
The emulator stores budgets, actions, monitors and subscriptions, but it has no bill: budgets
never fill up, actions stay in standby and no anomaly is ever found. On AWS, a user-defined tag
appears in budgets and Cost Explorer only after someone **activates it as a cost allocation tag**
in the Billing console of the management account. The first two
action-enabled budgets in an account are free, then each costs about $0.10 a day; Cost Anomaly
Detection is free.
:::

**Explore:**

- The guardrail is attached at 120%. Who should detach it, and when? What happens on the first
  day of the next month?
- Why does the anomaly alert need both conditions? Think of a $5 service that triples, and of a
  $40,000 service that grows by $300.
- Development accounts have no tags to filter on. How would you budget for each account in an
  organization, and what could a budget action do there with `APPLY_SCP_POLICY`?
- How would you alert when the share of compute usage covered by Savings Plans drops below 80%?
