# Run a worker fleet on Spot, safely

A studio renders animation frames. Jobs arrive in the SQS queue `saa-render-jobs`; each worker
takes a job, renders for a few minutes and deletes the message when done. Most jobs arrive in a
nightly batch. The fleet costs too much on On-Demand, and the team wants to move it to **Spot**
without losing work.

`workers.tf` has the queue, the default VPC's subnets and a launch template `saa-workers`. Build
an Auto Scaling group named **`saa-workers`** that meets these requirements:

| # | Requirement |
|---|---|
| 1 | Runs in **every AZ** of the Region and can grow to **20** workers |
| 2 | **Exactly one** worker is On-Demand at all times; **all** other capacity is Spot |
| 3 | Spot may use **at least four** similar instance types from more than one family, chosen by the **price-capacity-optimized** strategy |
| 4 | Spot instances that EC2 flags as being at elevated risk of interruption are **replaced before** they are interrupted |
| 5 | A terminating worker is paused for **two minutes** so that it can return its job to the queue; if it does not answer, termination **continues** |
| 6 | Every day at **22:00 UTC** the fleet scales to min 2, max 20, desired 10; at **06:00 UTC** back to min 1, max 4, desired 1 |

No step-by-step guide this time: use the lessons, the hints and the checks. **Apply** takes
about a minute while the group launches its instances.

:::note About the emulator
The emulator stores the group, its mixed instances policy, the hook and the schedule, and starts
placeholder instances — there are no Spot markets or interruptions to watch. The checks read the
configuration back.
:::

**Explore:**

- `aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names saa-workers --query 'AutoScalingGroups[0].MixedInstancesPolicy'`
  — how would the group's cost change with `on_demand_percentage_above_base_capacity = 20`?
- Why does the queue's visibility timeout (15 minutes) matter when a worker is interrupted in
  the middle of a job, even without the lifecycle hook?
- A worker could also finish its job instead of returning it. When would two minutes not be
  enough, and what would you change in the job design?
