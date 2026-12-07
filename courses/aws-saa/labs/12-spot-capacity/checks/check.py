"""Checks for the Spot worker fleet lab.

Usage: check.py group|distribution|diversity|rebalance|hook|schedule
"""

import sys

from cloudlearn.checks import aws, expect, fail

NAME = "saa-workers"

ec2 = aws("ec2")
autoscaling = aws("autoscaling")


def group():
    groups = autoscaling.describe_auto_scaling_groups(AutoScalingGroupNames=[NAME])["AutoScalingGroups"]
    expect(groups, f"No Auto Scaling group named {NAME}. Run Apply and fix any errors it reports.")
    return groups[0]


def mixed_policy():
    policy = group().get("MixedInstancesPolicy")
    expect(policy, f"{NAME} launches from a single launch template without a mixed instances policy, "
           "so it cannot combine On-Demand and Spot.")
    return policy


step = sys.argv[1]

if step == "group":
    asg = group()
    subnets = [s for s in asg["VPCZoneIdentifier"].split(",") if s]
    zones = {s["AvailabilityZone"] for s in ec2.describe_subnets(SubnetIds=subnets)["Subnets"]} if subnets else set()
    expect(len(zones) >= 3, f"The group uses {len(zones)} AZ(s). Spot capacity differs per AZ: use every AZ's subnet.")
    expect(asg["MaxSize"] >= 20, f"The group can grow to {asg['MaxSize']} instances; the night shift needs 20.")
    print(f"{NAME} spans {len(zones)} AZs and can grow to {asg['MaxSize']} instances")

elif step == "distribution":
    dist = mixed_policy().get("InstancesDistribution", {})
    base = dist.get("OnDemandBaseCapacity", 0)
    above = dist.get("OnDemandPercentageAboveBaseCapacity", 100)
    strategy = dist.get("SpotAllocationStrategy", "lowest-price")
    expect(base == 1, f"The On-Demand base is {base}; keep exactly one worker that Spot cannot interrupt.")
    expect(above == 0, f"{above}% of the capacity above the base is On-Demand; the rest should all be Spot.")
    expect(strategy == "price-capacity-optimized",
           f"The Spot allocation strategy is {strategy}. Use price-capacity-optimized to pick pools that are "
           "cheap and least likely to be interrupted.")
    print("One On-Demand worker, everything else on Spot, price-capacity-optimized")

elif step == "diversity":
    template = mixed_policy().get("LaunchTemplate", {})
    overrides = template.get("Overrides", [])
    types = {o["InstanceType"] for o in overrides if o.get("InstanceType")}
    flexible = any("InstanceRequirements" in o for o in overrides)
    expect(flexible or len(types) >= 4,
           f"The group may use {len(types) or 1} instance type(s). Allow at least four similar types "
           "(or attribute-based instance requirements) so Spot has more capacity pools.")
    families = {t.split(".")[0] for t in types}
    expect(flexible or len(families) >= 2, "All instance types are from one family; mix families such as c7i, c6i and c7a.")
    print(f"{len(types)} instance types from {len(families)} families" if not flexible
          else "Attribute-based instance type selection")

elif step == "rebalance":
    expect(group().get("CapacityRebalance"), "Capacity rebalancing is off, so Spot instances are replaced only "
           "after they are interrupted.")
    print("Capacity rebalancing replaces at-risk Spot instances early")

elif step == "hook":
    group()
    hooks = autoscaling.describe_lifecycle_hooks(AutoScalingGroupName=NAME)["LifecycleHooks"]
    terminating = [h for h in hooks if h["LifecycleTransition"] == "autoscaling:EC2_INSTANCE_TERMINATING"]
    expect(terminating, "No lifecycle hook pauses instances when they terminate.")
    hook = terminating[0]
    expect(hook.get("HeartbeatTimeout") == 120,
           f"The hook waits {hook.get('HeartbeatTimeout')} seconds; a Spot interruption leaves two minutes, so use 120.")
    expect(hook.get("DefaultResult") == "CONTINUE",
           "If a worker never answers, the hook should CONTINUE the termination rather than ABANDON it.")
    print("Terminating workers get two minutes to hand back their job")

elif step == "schedule":
    group()
    actions = autoscaling.describe_scheduled_actions(AutoScalingGroupName=NAME)["ScheduledUpdateGroupActions"]
    by_cron = {a.get("Recurrence"): a for a in actions}
    night, day = by_cron.get("0 22 * * *"), by_cron.get("0 6 * * *")
    expect(night, "No scheduled action with the recurrence \"0 22 * * *\" (22:00 UTC every day).")
    expect(day, "No scheduled action with the recurrence \"0 6 * * *\" (06:00 UTC every day).")
    expect((night.get("MinSize"), night.get("MaxSize"), night.get("DesiredCapacity")) == (2, 20, 10),
           "The night shift should set min 2, max 20 and desired 10.")
    expect((day.get("MinSize"), day.get("MaxSize"), day.get("DesiredCapacity")) == (1, 4, 1),
           "The day shift should set min 1, max 4 and desired 1.")
    print("Night shift at 22:00 UTC (10 workers), day shift at 06:00 UTC (1 worker)")

else:
    fail(f"Unknown step {step}")
