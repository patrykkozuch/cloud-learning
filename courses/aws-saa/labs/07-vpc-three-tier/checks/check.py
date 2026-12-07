"""Checks for the three-tier VPC lab.

Usage: check.py vpc|tiers|public|app|data
"""

import ipaddress
import sys

from cloudlearn.checks import aws, expect, fail

VPC_NAME = "saa-three-tier"
VPC_CIDR = "10.20.0.0/16"
TIERS = ("public", "app", "data")

ec2 = aws("ec2")


def tag(resource, key):
    return next((t["Value"] for t in resource.get("Tags", []) if t["Key"] == key), None)


def find_vpc():
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [VPC_NAME]}])["Vpcs"]
    if not vpcs:
        fail(f"No VPC tagged Name = {VPC_NAME}. Run Apply and fix any errors it reports.")
    return vpcs[0]


def subnets_by_tier(vpc_id):
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["Subnets"]
    tiers = {tier: [] for tier in TIERS}
    for subnet in subnets:
        tier = tag(subnet, "Tier")
        if tier in tiers:
            tiers[tier].append(subnet)
    return tiers


def route_tables(vpc_id):
    """Map each subnet ID to the route table it uses (explicit association or the main table)."""
    tables = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["RouteTables"]
    main, by_subnet = None, {}
    for table in tables:
        for assoc in table.get("Associations", []):
            if assoc.get("Main"):
                main = table
            elif assoc.get("SubnetId"):
                by_subnet[assoc["SubnetId"]] = table
    return lambda subnet_id: by_subnet.get(subnet_id, main)


def default_route(table):
    for route in (table or {}).get("Routes", []):
        if route.get("DestinationCidrBlock") == "0.0.0.0/0" or route.get("DestinationIpv6CidrBlock") == "::/0":
            return route
    return None


def name_of(subnet):
    return tag(subnet, "Name") or subnet["SubnetId"]


def tier_subnets(tier):
    vpc = find_vpc()
    subnets = subnets_by_tier(vpc["VpcId"])[tier]
    expect(subnets, f"No subnets tagged Tier = {tier} yet.")
    return vpc, subnets


step = sys.argv[1]

if step == "vpc":
    vpc = find_vpc()
    expect(vpc["CidrBlock"] == VPC_CIDR, f"The VPC uses {vpc['CidrBlock']}; expected {VPC_CIDR}.")
    for attribute, key in (("enableDnsSupport", "EnableDnsSupport"), ("enableDnsHostnames", "EnableDnsHostnames")):
        value = ec2.describe_vpc_attribute(VpcId=vpc["VpcId"], Attribute=attribute)[key]["Value"]
        expect(value, f"{attribute} is off for the VPC.")
    print(f"VPC {VPC_NAME} ({VPC_CIDR}) with DNS support and hostnames")

elif step == "tiers":
    vpc = find_vpc()
    network = ipaddress.ip_network(VPC_CIDR)
    for tier, subnets in subnets_by_tier(vpc["VpcId"]).items():
        expect(subnets, f"No subnets tagged Tier = {tier} yet.")
        zones = sorted({s["AvailabilityZone"] for s in subnets})
        expect(len(subnets) == 2, f"The {tier} tier has {len(subnets)} subnets; expected one in each of two AZs.")
        expect(len(zones) == 2, f"Both {tier} subnets are in {zones[0]}. Put one in each AZ.")
        for subnet in subnets:
            expect(ipaddress.ip_network(subnet["CidrBlock"]).subnet_of(network),
                   f"{name_of(subnet)} ({subnet['CidrBlock']}) is outside {VPC_CIDR}.")
    print("Public, app and data tiers each have a subnet in two AZs")

elif step == "public":
    vpc, subnets = tier_subnets("public")
    igws = ec2.describe_internet_gateways(
        Filters=[{"Name": "attachment.vpc-id", "Values": [vpc["VpcId"]]}])["InternetGateways"]
    expect(igws, "No internet gateway is attached to the VPC.")
    igw_id = igws[0]["InternetGatewayId"]
    table_for = route_tables(vpc["VpcId"])
    for subnet in subnets:
        route = default_route(table_for(subnet["SubnetId"]))
        expect(route and route.get("GatewayId") == igw_id,
               f"{name_of(subnet)} has no 0.0.0.0/0 route to the internet gateway.")
        expect(subnet.get("MapPublicIpOnLaunch"), f"{name_of(subnet)} does not assign public IPs at launch.")
    print("Public subnets route to the internet gateway")

elif step == "app":
    vpc, subnets = tier_subnets("app")
    table_for = route_tables(vpc["VpcId"])
    nat_gateways = {
        nat["NatGatewayId"]: nat
        for nat in ec2.describe_nat_gateways(Filters=[{"Name": "vpc-id", "Values": [vpc["VpcId"]]}])["NatGateways"]
        if nat.get("State") in ("pending", "available")
    }
    public = {s["SubnetId"]: s for s in subnets_by_tier(vpc["VpcId"])["public"]}
    used = set()
    for subnet in subnets:
        expect(not subnet.get("MapPublicIpOnLaunch"), f"{name_of(subnet)} assigns public IPs; app subnets must not.")
        route = default_route(table_for(subnet["SubnetId"]))
        expect(route, f"{name_of(subnet)} has no 0.0.0.0/0 route, so its instances cannot download updates.")
        expect(not route.get("GatewayId", "").startswith("igw-"),
               f"{name_of(subnet)} routes to the internet gateway, which would make it a public subnet.")
        nat = nat_gateways.get(route.get("NatGatewayId"))
        expect(nat, f"{name_of(subnet)} does not send 0.0.0.0/0 to a NAT gateway.")
        expect(nat["SubnetId"] in public, f"The NAT gateway for {name_of(subnet)} is not in a public subnet.")
        nat_zone = public[nat["SubnetId"]]["AvailabilityZone"]
        expect(nat_zone == subnet["AvailabilityZone"],
               f"{name_of(subnet)} in {subnet['AvailabilityZone']} uses the NAT gateway in {nat_zone}. "
               "If that AZ fails, this subnet loses internet access too.")
        used.add(nat["NatGatewayId"])
    expect(len(used) == len(subnets), "Each AZ's app subnet should use its own NAT gateway.")
    print("Each app subnet reaches the internet through the NAT gateway in its own AZ")

elif step == "data":
    vpc, subnets = tier_subnets("data")
    table_for = route_tables(vpc["VpcId"])
    for subnet in subnets:
        expect(not subnet.get("MapPublicIpOnLaunch"), f"{name_of(subnet)} assigns public IPs; data subnets must not.")
        table = table_for(subnet["SubnetId"])
        route = default_route(table)
        expect(not route, f"{name_of(subnet)} has a default route ({route and (route.get('GatewayId') or route.get('NatGatewayId'))}); "
               "the data tier must have no path to the internet.")
        others = [r for r in table.get("Routes", []) if r.get("GatewayId") != "local"]
        expect(not others, f"{name_of(subnet)} has routes besides the local route.")
    print("Data subnets have only the local route")

else:
    fail(f"Unknown step {step}")
