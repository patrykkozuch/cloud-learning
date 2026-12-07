"""Checks for the web cluster lab. Usage: check.py alb|target-group|routing|asg|output"""

import sys

from cloudlearn.checks import aws, expect, terraform_output, terraform_resources

SERVER_PORT = 8080


def one(resource_type: str, todo: str) -> dict:
    """The values of the only resource of this type in the state."""
    found = terraform_resources(resource_type)
    expect(found, f"There is no {resource_type} in the state yet. {todo}, then Apply.")
    expect(len(found) == 1, f"Expected one {resource_type}, found: {', '.join(r['address'] for r in found)}")
    return found[0]["values"]


def forwards_to(action: dict, target_group_arn: str) -> bool:
    if action.get("Type") != "forward":
        return False
    arns = {action.get("TargetGroupArn")}
    arns |= {t.get("TargetGroupArn") for t in (action.get("ForwardConfig") or {}).get("TargetGroups", [])}
    return target_group_arn in arns


elb = aws("elbv2")
step = sys.argv[1]

if step == "alb":
    lb = one("aws_lb", "Complete aws_lb.web in alb.tf")
    real = elb.describe_load_balancers(LoadBalancerArns=[lb["arn"]])["LoadBalancers"][0]
    expect(real.get("Type") == "application", f"The load balancer's type is {real.get('Type')!r}; expected 'application'.")
    subnets = [zone["SubnetId"] for zone in real.get("AvailabilityZones", [])]
    expect(len(subnets) >= 2, f"The load balancer is in {len(subnets)} subnet(s); an ALB needs at least two. "
           "Use data.aws_subnets.default.ids.")
    expect(real.get("SecurityGroups"), "The load balancer has no security group. Attach aws_security_group.alb.")
    listeners = elb.describe_listeners(LoadBalancerArn=lb["arn"])["Listeners"]
    found = [(listener["Port"], listener["Protocol"]) for listener in listeners]
    expect((80, "HTTP") in found, f"No HTTP listener on port 80 (listeners: {found or 'none'}).")
    print(f"ALB {real['LoadBalancerName']} listens for HTTP on port 80 in {len(subnets)} subnets")

elif step == "target-group":
    tg = one("aws_lb_target_group", "Add an aws_lb_target_group in alb.tf")
    real = elb.describe_target_groups(TargetGroupArns=[tg["arn"]])["TargetGroups"][0]
    expect(real.get("Port") == SERVER_PORT,
           f"The target group sends traffic to port {real.get('Port')}, but the servers listen on var.server_port "
           f"({SERVER_PORT}). Use `port = var.server_port`.")
    expect(real.get("Protocol") == "HTTP", f"The target group's protocol is {real.get('Protocol')!r}; expected HTTP.")
    vpc_id = aws("ec2").describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}])["Vpcs"][0]["VpcId"]
    expect(real.get("VpcId") == vpc_id, "The target group is not in the default VPC. Use `vpc_id = data.aws_vpc.default.id`.")
    expect(real.get("HealthCheckPath") == "/", f"The health check path is {real.get('HealthCheckPath')!r}; expected '/'.")
    print(f"Target group {real['TargetGroupName']} sends HTTP to port {SERVER_PORT} and health-checks /")

elif step == "routing":
    listener = one("aws_lb_listener", "Complete aws_lb_listener.http in alb.tf")
    tg = one("aws_lb_target_group", "Add an aws_lb_target_group in alb.tf")
    rules = elb.describe_rules(ListenerArn=listener["arn"])["Rules"]
    for rule in rules:
        if not any(forwards_to(action, tg["arn"]) for action in rule.get("Actions", [])):
            continue
        if rule.get("IsDefault"):
            print("The listener's default action forwards every request to the target group")
            sys.exit(0)
        paths = [value for condition in rule.get("Conditions", []) if condition.get("Field") == "path-pattern"
                 for value in (condition.get("PathPatternConfig") or {}).get("Values") or condition.get("Values") or []]
        expect("*" in paths, f"Rule {rule.get('Priority')} forwards only the paths {paths}. Match every path with "
               "a path_pattern condition of [\"*\"].")
        print(f"Listener rule {rule.get('Priority')} forwards every path to the target group")
        sys.exit(0)
    expect(False, "Nothing forwards requests to the target group yet. Add an aws_lb_listener_rule with a `forward` "
           "action to aws_lb_target_group.web.arn and a path_pattern condition of [\"*\"].")

elif step == "asg":
    group = one("aws_autoscaling_group", "Fix any errors that Plan shows")
    tg = one("aws_lb_target_group", "Add an aws_lb_target_group in alb.tf")
    real = aws("autoscaling").describe_auto_scaling_groups(AutoScalingGroupNames=[group["name"]])["AutoScalingGroups"][0]
    expect(tg["arn"] in real.get("TargetGroupARNs", []),
           "The Auto Scaling group does not register its instances in the target group. "
           "Set `target_group_arns = [aws_lb_target_group.web.arn]`.")
    expect(real.get("HealthCheckType") == "ELB",
           f"health_check_type is {real.get('HealthCheckType')!r}. Set it to \"ELB\" so instances that fail the "
           "load balancer's health check are replaced.")
    print(f"{real['AutoScalingGroupName']} registers its instances in the target group and uses ELB health checks")

elif step == "output":
    lb = one("aws_lb", "Complete aws_lb.web in alb.tf")
    dns = terraform_output("alb_dns_name")
    expect(dns == lb["dns_name"], f"alb_dns_name is {dns!r}; expected the load balancer's DNS name, "
           "aws_lb.web.dns_name.")
    print(f"alb_dns_name = {dns}")
