"""Checks for the dynamic rules challenge. Usage: check.py dev|data-driven|prod|outputs

`dev` inspects what was applied (terraform.tfvars sets environment = "dev"). The others make
plans with other variable values and inspect them, so nothing else is applied.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from cloudlearn.checks import aws, expect, terraform_outputs, workspace

DEV_RULES = {"http": (80, ["0.0.0.0/0"]), "https": (443, ["0.0.0.0/0"]), "ssh": (22, ["10.0.0.0/8"])}
EXTRA_RULES = ('ingress_rules={ http = { port = 80, cidr_blocks = ["0.0.0.0/0"] }, '
               'ssh = { port = 22, cidr_blocks = ["10.0.0.0/8"] }, '
               'metrics = { port = 9100, cidr_blocks = ["10.0.0.0/8"] } }')


def plan(*variables: str) -> dict:
    """Plan with extra -var values and return `terraform show -json` of the saved plan."""
    with tempfile.TemporaryDirectory() as tmp:
        plan_file = str(Path(tmp) / "check.tfplan")
        args = ["terraform", "plan", "-input=false", "-no-color", "-lock=false", f"-out={plan_file}"]
        args += [f"-var={v}" for v in variables]
        run = subprocess.run(args, cwd=workspace(), capture_output=True, text=True, timeout=240)
        expect(run.returncode == 0, f"`terraform plan -var {' -var '.join(variables)}` failed:\n"
               f"{(run.stdout + run.stderr).strip()[-1500:]}")
        show = subprocess.run(["terraform", "show", "-json", plan_file], cwd=workspace(),
                              capture_output=True, text=True, timeout=120)
        return json.loads(show.stdout)


def planned_ports(planned: dict) -> set[int]:
    """Ports opened by the planned security group(s), as inline rules or separate rule resources."""
    ports: set[int] = set()
    for change in planned.get("resource_changes", []):
        after = change["change"].get("after") or {}
        if "delete" in change["change"]["actions"] and "create" not in change["change"]["actions"]:
            continue
        if change["type"] == "aws_security_group":
            ports |= {rule["from_port"] for rule in after.get("ingress") or []}
        elif change["type"] == "aws_vpc_security_group_ingress_rule":
            ports.add(after.get("from_port"))
    return ports


def log_groups(planned: dict) -> list[dict]:
    return [c["change"].get("after") or {} for c in planned.get("resource_changes", [])
            if c["type"] == "aws_cloudwatch_log_group" and "create" in c["change"]["actions"]]


step = sys.argv[1]

if step == "dev":
    groups = aws("ec2").describe_security_groups(Filters=[{"Name": "group-name", "Values": ["dynamic-web-dev"]}])
    expect(groups["SecurityGroups"], "Security group dynamic-web-dev not found. Name it dynamic-web-<environment> "
           "and Apply.")
    found = {}
    for permission in groups["SecurityGroups"][0].get("IpPermissions", []):
        for ip_range in permission.get("IpRanges", []):
            entry = found.setdefault(permission.get("FromPort"), {"cidrs": [], "descriptions": set()})
            entry["cidrs"].append(ip_range.get("CidrIp"))
            entry["descriptions"].add(ip_range.get("Description"))
    for name, (port, cidrs) in DEV_RULES.items():
        expect(port in found, f"dynamic-web-dev has no rule for {name} (port {port}). Open ports: {sorted(found)}.")
        expect(sorted(found[port]["cidrs"]) == sorted(cidrs),
               f"Port {port} is open to {found[port]['cidrs']}; expected {cidrs}.")
        expect(name in found[port]["descriptions"], f"The rule for port {port} should have the description "
               f"{name!r}, the map key.")
    expect(set(found) == {p for p, _ in DEV_RULES.values()}, f"dynamic-web-dev opens {sorted(found)}; expected "
           "only the ports in ingress_rules.")
    print("dynamic-web-dev has one rule per entry in ingress_rules, described by its key")

elif step == "data-driven":
    ports = planned_ports(plan("environment=dev", EXTRA_RULES))
    expect(ports == {80, 22, 9100}, f"With an ingress_rules map of http, ssh and metrics (9100), the plan opens "
           f"{sorted(ports)}; expected [22, 80, 9100]. Generate the rules from var.ingress_rules instead of "
           "writing them out.")
    print("Changing ingress_rules changes the rules: no rule is hard-coded")

elif step == "prod":
    planned = plan("environment=prod")
    ports = planned_ports(planned)
    expect(ports, "The prod plan opens no ports at all.")
    expect(22 not in ports, f"In prod the plan still opens port 22 (ports: {sorted(ports)}). Skip the ssh entry "
           "when environment is prod.")
    expect(ports == {80, 443}, f"In prod the plan opens {sorted(ports)}; expected [80, 443].")
    created = log_groups(planned)
    expect(len(created) == 1, f"In prod the plan should create one audit log group, found {len(created)}. "
           "Use count = <condition> ? 1 : 0.")
    expect(created[0].get("retention_in_days") == 365, f"The audit log group keeps logs for "
           f"{created[0].get('retention_in_days')} days; expected 365.")
    output = planned.get("planned_values", {}).get("outputs", {}).get("audit_log_group", {}).get("value")
    expect(output == created[0].get("name"), f"In prod, audit_log_group should be the log group's name, "
           f"{created[0].get('name')!r}; the plan says {output!r}. Use one(aws_cloudwatch_log_group.audit[*].name).")
    print("In prod, SSH is closed and an audit log group with 365 days of retention is planned")

elif step == "outputs":
    outputs = terraform_outputs()
    expect("rule_ports" in outputs, "There is no output rule_ports yet. Declare it and Apply.")
    ports = outputs.get("rule_ports")
    expect(isinstance(ports, list), f"rule_ports should be a list of ports, got {ports!r}.")
    expect(sorted(ports) == [22, 80, 443], f"rule_ports is {ports}; expected the ports 22, 80 and 443 in any order.")
    expect(outputs.get("audit_log_group") is None, f"In dev there is no audit log group, so audit_log_group should "
           f"be null; it is {outputs.get('audit_log_group')!r}.")
    expect(not [r for r in aws("logs").describe_log_groups(logGroupNamePrefix="/dynamic-web/dev").get("logGroups", [])],
           "A /dynamic-web/dev log group exists, but dev should have none.")
    print("rule_ports lists the open ports, and audit_log_group is null in dev")
