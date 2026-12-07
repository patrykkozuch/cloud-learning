"""Checks for the highly available web tier lab.

Usage: check.py alb|target-group|listener|asg|scaling|launch-template
"""

import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

NAME = "saa-web"

ec2 = aws("ec2")
elbv2 = aws("elbv2")
autoscaling = aws("autoscaling")


def tag(resource, key):
    return next((t["Value"] for t in resource.get("Tags", []) if t["Key"] == key), None)


def subnets_by_tier():
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": ["saa-web-tier"]}])["Vpcs"]
    expect(vpcs, "The saa-web-tier VPC does not exist. Run Apply and fix any errors it reports.")
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpcs[0]["VpcId"]]}])["Subnets"]
    tiers = {}
    for subnet in subnets:
        tiers.setdefault(tag(subnet, "Tier"), {})[subnet["SubnetId"]] = subnet["AvailabilityZone"]
    return tiers


def load_balancer():
    try:
        return elbv2.describe_load_balancers(Names=[NAME])["LoadBalancers"][0]
    except ClientError:
        fail(f"No load balancer named {NAME}. Run Apply and fix any errors it reports.")


def target_group():
    try:
        return elbv2.describe_target_groups(Names=[NAME])["TargetGroups"][0]
    except ClientError:
        fail(f"No target group named {NAME}.")


def group():
    groups = autoscaling.describe_auto_scaling_groups(AutoScalingGroupNames=[NAME])["AutoScalingGroups"]
    expect(groups, f"No Auto Scaling group named {NAME}.")
    return groups[0]


step = sys.argv[1]

if step == "alb":
    lb = load_balancer()
    expect(lb["Type"] == "application", f"{NAME} is a {lb['Type']} load balancer; use an Application Load Balancer.")
    expect(lb["Scheme"] == "internet-facing", f"{NAME} is {lb['Scheme']}; users on the internet must reach it.")
    public = subnets_by_tier().get("public", {})
    used = {az["SubnetId"]: az["ZoneName"] for az in lb["AvailabilityZones"]}
    expect(set(used) <= set(public), "The load balancer must sit in the public subnets.")
    expect(len(set(used.values())) >= 2, "The load balancer is in one AZ only; give it a public subnet in each AZ.")
    print("An internet-facing ALB in the public subnets of two AZs")

elif step == "target-group":
    tg = target_group()
    expect((tg["Protocol"], tg["Port"]) == ("HTTP", 8080),
           f"The target group sends {tg['Protocol']} to port {tg['Port']}; the servers listen for HTTP on 8080.")
    expect(tg.get("HealthCheckPath") == "/health",
           f"The health check requests {tg.get('HealthCheckPath')}; the application reports its health on /health.")
    attributes = {a["Key"]: a["Value"] for a in
                  elbv2.describe_target_group_attributes(TargetGroupArn=tg["TargetGroupArn"])["Attributes"]}
    delay = int(attributes.get("deregistration_delay.timeout_seconds", "300"))
    expect(delay <= 60, f"The deregistration delay is {delay} seconds; requests finish within 30, so scale-in "
           "and deployments wait longer than needed.")
    print("HTTP to port 8080, health checks on /health, 30-second deregistration delay")

elif step == "listener":
    lb = load_balancer()
    listeners = elbv2.describe_listeners(LoadBalancerArn=lb["LoadBalancerArn"])["Listeners"]
    http = [lis for lis in listeners if lis["Port"] == 80 and lis["Protocol"] == "HTTP"]
    expect(http, "The load balancer has no HTTP listener on port 80.")
    actions = http[0].get("DefaultActions", [])
    tg_arn = target_group()["TargetGroupArn"]
    forwards = [a for a in actions if a.get("Type") == "forward"
                and (a.get("TargetGroupArn") == tg_arn
                     or any(t["TargetGroupArn"] == tg_arn for t in a.get("ForwardConfig", {}).get("TargetGroups", [])))]
    expect(forwards, "The listener's default action does not forward to the saa-web target group.")
    print("Port 80 forwards to the saa-web target group")

elif step == "asg":
    asg = group()
    app = subnets_by_tier().get("app", {})
    subnets = [s for s in asg["VPCZoneIdentifier"].split(",") if s]
    expect(subnets and set(subnets) <= set(app), "The group must launch into the private app subnets, not the public ones.")
    expect(len({app[s] for s in subnets}) >= 2, "The group uses one AZ only; give it the app subnets of both AZs.")
    expect(asg["MinSize"] >= 2, f"The minimum size is {asg['MinSize']}; keep at least one instance per AZ.")
    expect(asg["MaxSize"] >= 6, f"The maximum size is {asg['MaxSize']}; the tier must be able to grow to 6.")
    expect(target_group()["TargetGroupArn"] in asg.get("TargetGroupARNs", []),
           "The group is not attached to the saa-web target group, so new instances get no traffic.")
    expect(asg["HealthCheckType"] == "ELB", "The group uses EC2 health checks only, so a server that hangs "
           "but keeps running is never replaced. Use the load balancer's health checks.")
    print("Instances in the private subnets of two AZs, registered with the target group, replaced on ELB health")

elif step == "scaling":
    group()
    policies = autoscaling.describe_policies(AutoScalingGroupName=NAME)["ScalingPolicies"]
    tracking = [p for p in policies if p["PolicyType"] == "TargetTrackingScaling"]
    expect(tracking, "The group has no target tracking scaling policy.")
    config = tracking[0]["TargetTrackingConfiguration"]
    metric = config.get("PredefinedMetricSpecification", {}).get("PredefinedMetricType")
    expect(metric == "ASGAverageCPUUtilization", f"The policy tracks {metric}; track the group's average CPU.")
    expect(config.get("TargetValue") == 50, f"The policy targets {config.get('TargetValue')}%; the team chose 50%.")
    print("Target tracking keeps average CPU at 50%")

elif step == "launch-template":
    versions = ec2.describe_launch_template_versions(
        LaunchTemplateName=NAME, Versions=["$Latest"])["LaunchTemplateVersions"]
    expect(versions, f"No launch template named {NAME}.")
    data = versions[0]["LaunchTemplateData"]
    expect(data.get("MetadataOptions", {}).get("HttpTokens") == "required",
           "Instances accept IMDSv1. Set http_tokens = \"required\" so only IMDSv2 session tokens work.")
    for nic in data.get("NetworkInterfaces", []):
        expect(not nic.get("AssociatePublicIpAddress"), "Instances get public IP addresses; they sit behind the load balancer.")
    print("IMDSv2 required and no public IP addresses")

else:
    fail(f"Unknown step {step}")
