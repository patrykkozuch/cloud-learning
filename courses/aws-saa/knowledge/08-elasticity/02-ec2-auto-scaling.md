---
title: EC2 Auto Scaling
minutes: 30
objectives:
  - Build Auto Scaling groups that span AZs and replace unhealthy instances
  - Choose target tracking, step, scheduled or predictive scaling for a traffic pattern
  - Scale a queue-processing fleet on backlog per instance
  - Use lifecycle hooks, warm pools, instance refresh and mixed instances policies
key_points:
  - An Auto Scaling group keeps its desired capacity between min and max, across the AZs of its subnets
  - With ELB health checks, instances that fail the load balancer's check are replaced, not just ones that stop
  - Target tracking is the default choice; scheduled scaling for known times; predictive scaling for recurring daily or weekly patterns
  - For queue workers, track backlog per instance (messages ÷ instances) rather than CPU
  - Lifecycle hooks pause instances while launching or terminating; warm pools keep pre-initialized instances ready
  - Mixed instances policies combine On-Demand and Spot across many instance types
pretest: [asg-target-tracking, asg-elb-health]
labs: [web-tier-ha, spot-capacity]
---

**EC2 Auto Scaling** keeps the right number of instances running: it replaces instances that
fail, and adds or removes instances as load changes. It costs nothing beyond the instances.

## The group

An **Auto Scaling group** (ASG) launches instances from a **launch template** into the subnets
you list — one per AZ for high availability — and keeps **desired capacity** between **min** and
**max**. It balances instances across AZs and, after an AZ recovers, rebalances.

**Health checks** decide when to replace an instance:

- **EC2** (default): only instance status checks — a stopped or impaired instance.
- **ELB**: also the load balancer's health checks. An instance that runs but returns errors is
  replaced. Set a **grace period** that covers the instance's startup time.

```mermaid
flowchart LR
  cw[CloudWatch metrics] --> policy[Scaling policy]
  policy -->|desired 2 → 5| asg[Auto Scaling group<br/>min 2, max 10]
  asg -->|launch / terminate| az1[Instances AZ a]
  asg --> az2[Instances AZ b]
  az1 & az2 --> tg[ALB target group<br/>health checks]
  tg -->|unhealthy| asg
```

## Scaling policies

| Policy | How it works | Use for |
|---|---|---|
| **Target tracking** | Keep a metric at a target (average CPU 50%, `ALBRequestCountPerTarget` 1,000); Auto Scaling creates and manages the alarms | Default for most workloads |
| **Step scaling** | CloudWatch alarm with steps: +2 instances at 70% CPU, +4 at 85% | Fine control over large, sudden changes |
| **Simple scaling** | One adjustment per alarm, then a cooldown | Legacy; prefer the others |
| **Scheduled** | Change min, max and desired at a time or on a cron schedule | Known events: business hours, a sale, nightly batches |
| **Predictive** | Forecasts load from up to 14 days of history and scales **ahead** of it | Recurring daily or weekly patterns with slow-starting instances |

A **default instance warmup** tells Auto Scaling how long new instances take before their
metrics count, so it does not over-scale while they boot.

:::exam
"Scale on a queue" → do **not** track CPU or queue length alone. Publish a custom metric
**backlog per instance** (`ApproximateNumberOfMessagesVisible` ÷ running instances) and use
target tracking with the acceptable backlog (longest acceptable latency ÷ average processing
time per message). And "the application is slow every morning at 9:00 because scaling reacts too
late" → **scheduled** or **predictive** scaling.
:::

```question
id: asg-morning-spike
prompt: >-
  An internal application gets a sharp traffic spike every weekday at 8:45 when employees log in.
  Target tracking adds instances, but they need 10 minutes to start, and users see slow responses
  until then. What should the solutions architect add?
choices:
  - text: A scheduled action, or predictive scaling, that raises capacity shortly before 8:45 on weekdays
    correct: true
  - text: A lower CPU target in the target tracking policy
    why: It keeps more instances all day and still reacts after the spike starts.
  - text: Simple scaling with a shorter cooldown
    why: It still reacts only after the metric rises.
  - text: Larger instance types
    why: More cost all day, and the spike may still exceed capacity.
explanation: Known, recurring load is best handled by scaling ahead of it, by schedule or forecast.
```

## Lifecycle hooks, warm pools and instance refresh

- **Lifecycle hooks** pause an instance in `Pending:Wait` (launching) or `Terminating:Wait`
  (terminating) until you complete the action or the heartbeat timeout ends. Use them to install
  software, register with a service, copy logs, or drain work before termination.
- **Warm pools** keep pre-initialized instances (stopped, hibernated or running) next to the
  group. Scale-out takes them instead of booting new instances — great for applications with long
  initialization.
- **Instance refresh** replaces instances gradually after a launch template change, keeping a
  minimum healthy percentage, with optional checkpoints and automatic rollback.
- **Scale-in protection** keeps specific instances (for example, ones running a long job) from
  being chosen when the group shrinks. Termination policies decide which instances go first —
  by default, balancing AZs and preferring older launch templates.

## Mixed instances and Spot

A **mixed instances policy** lets one group use several instance types (listed, or chosen by
attributes such as vCPUs and memory) and both purchase options:

- `on_demand_base_capacity`: the first N instances are always On-Demand.
- `on_demand_percentage_above_base_capacity`: the On-Demand share of everything above the base.
- `spot_allocation_strategy`: **price-capacity-optimized** chooses deep, cheap Spot pools.
- **Capacity rebalancing** launches a replacement when a Spot instance gets a rebalance
  recommendation, before the interruption.

```card
id: c-asg-backlog
front: Which metric should scale a fleet of SQS workers?
back: Backlog per instance — visible messages divided by in-service instances — tracked against an acceptable backlog (latency target ÷ processing time per message).
```

```question
id: asg-lifecycle-logs
prompt: >-
  When an Auto Scaling group scales in, the application's local log files are lost before they
  are shipped to Amazon S3. How can the solutions architect make sure the logs are copied first?
choices:
  - text: Add a lifecycle hook for the terminating transition, copy the logs, then complete the lifecycle action
    correct: true
  - text: Increase the health check grace period
    why: That affects new instances, not terminating ones.
  - text: Enable instance scale-in protection on all instances
    why: The group could then never scale in.
  - text: Use a warm pool
    why: Warm pools speed up scale-out; they do not delay termination.
explanation: A terminating lifecycle hook pauses the instance until the work is done or the timeout expires.
```

```reflect
prompt: Your Auto Scaling group uses EC2 health checks, a CPU target of 50%, and instances that take 8 minutes to boot. Users complain about errors during deployments and slowness during spikes. What three changes would you make first?
answer: >-
  Switch to ELB health checks (with a grace period covering the boot time) so broken instances are
  replaced; shorten boot time by baking software into the AMI, or add a warm pool, so scaling
  reacts faster; and roll out new versions with instance refresh (minimum healthy percentage) and a
  deregistration delay so in-flight requests finish. If the spikes are predictable, add scheduled
  or predictive scaling as well.
```
