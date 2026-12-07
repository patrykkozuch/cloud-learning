"""Checks for the state isolation lab. Usage: check.py network|remote-state|app|workspace

The checks read the state files directly, so they work whichever CLI workspace is selected.
"""

import json
import sys

from cloudlearn.checks import aws, expect, workspace

NETWORK_STATE = "network/terraform.tfstate"
APP_STATE = "app/terraform.tfstate"
TEST_STATE = "app/terraform.tfstate.d/test/terraform.tfstate"


def state(relative: str, missing: str) -> dict:
    path = workspace() / relative
    expect(path.is_file() and path.stat().st_size, f"{relative} does not exist yet. {missing}")
    return json.loads(path.read_text())


def network_outputs() -> dict:
    outputs = state(NETWORK_STATE, "Click **Apply network** first.").get("outputs", {})
    values = {name: data.get("value") for name, data in outputs.items()}
    missing = [name for name in ("vpc_id", "vpc_cidr", "subnet_ids") if name not in values]
    expect(not missing, f"The network state has no output {', '.join(missing)}. Add the outputs to "
           "network/main.tf and click **Apply network**.")
    return values


def security_group(app_state: dict, where: str) -> dict:
    groups = [instance["attributes"] for resource in app_state.get("resources", [])
              if resource.get("mode") == "managed" and resource.get("type") == "aws_security_group"
              for instance in resource.get("instances", [])]
    expect(groups, f"There is no security group in {where}. Click **Apply app**.")
    return groups[0]


def check_in_vpc(name: str, net: dict) -> None:
    found = aws("ec2").describe_security_groups(Filters=[{"Name": "group-name", "Values": [name]}])["SecurityGroups"]
    expect(found, f"Security group {name} not found. Click **Apply app**.")
    group = found[0]
    expect(group.get("VpcId") == net["vpc_id"], f"{name} is in {group.get('VpcId')}, not in the network's VPC "
           f"{net['vpc_id']}. Use the vpc_id output from the remote state.")
    cidrs = [r.get("CidrIp") for rule in group.get("IpPermissions", []) for r in rule.get("IpRanges", [])]
    expect(net["vpc_cidr"] in cidrs, f"{name} allows {cidrs or 'nothing'}; expected the VPC's CIDR {net['vpc_cidr']}.")


step = sys.argv[1]

if step == "network":
    net = network_outputs()
    ec2 = aws("ec2")
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "vpc-id", "Values": [str(net["vpc_id"])]}])["Vpcs"]
    expect(vpcs, f"vpc_id is {net['vpc_id']!r}, which is not an existing VPC. Use aws_vpc.main.id.")
    expect(vpcs[0]["CidrBlock"] == net["vpc_cidr"], f"vpc_cidr is {net['vpc_cidr']!r}; the VPC's CIDR is "
           f"{vpcs[0]['CidrBlock']}.")
    subnets = net["subnet_ids"]
    expect(isinstance(subnets, list) and len(subnets) == 2,
           f"subnet_ids should be a list of the two subnet IDs, got {subnets!r}.")
    found = ec2.describe_subnets(Filters=[{"Name": "subnet-id", "Values": subnets}])["Subnets"]
    expect(len(found) == 2 and all(s["VpcId"] == net["vpc_id"] for s in found),
           f"subnet_ids {subnets} are not both subnets of {net['vpc_id']}.")
    print(f"The network exports {net['vpc_id']} ({net['vpc_cidr']}) and two subnets")

elif step == "remote-state":
    app = state(APP_STATE, "Click **Apply app** (in the default workspace).")
    readers = [r for r in app.get("resources", []) if r.get("mode") == "data" and r.get("type") == "terraform_remote_state"]
    expect(readers, "The app does not read the network's state. Add a `data \"terraform_remote_state\" \"network\"` "
           "block and click **Apply app**.")
    net = network_outputs()
    group = security_group(app, APP_STATE)
    expect(group.get("vpc_id") == net["vpc_id"], f"The app's security group uses the VPC {group.get('vpc_id')!r}, "
           f"not the network's {net['vpc_id']}. Set the locals from data.terraform_remote_state.network.outputs.")
    print("The app reads vpc_id and vpc_cidr from the network's state")

elif step == "app":
    net = network_outputs()
    check_in_vpc("isolation-app-default", net)
    print("isolation-app-default is in the network's VPC and allows the VPC's CIDR")

elif step == "workspace":
    net = network_outputs()
    test = state(TEST_STATE, "Create the workspace with `terraform -chdir=app workspace new test`, then click "
                 "**Apply app**.")
    group = security_group(test, "the test workspace's state")
    expect(group.get("name") == "isolation-app-test", f"The test workspace's security group is named "
           f"{group.get('name')!r}; expected isolation-app-test, from terraform.workspace.")
    check_in_vpc("isolation-app-test", net)
    default = security_group(state(APP_STATE, "Apply the app in the default workspace too."), APP_STATE)
    expect(default.get("id") != group.get("id"), "The default and test workspaces track the same security group.")
    print("The default and test workspaces each hold their own copy of the app")
