"""Checks for the transit gateway hub lab.

Usage: check.py hub|associations|reach|isolation|vpc-routes
"""

import ipaddress
import sys

from cloudlearn.checks import aws, expect, fail

VPCS = {"prod": "10.50.0.0/16", "dev": "10.51.0.0/16", "shared": "10.52.0.0/16"}

ec2 = aws("ec2")


def tag(resource, key):
    return next((t["Value"] for t in resource.get("Tags", []) if t["Key"] == key), None)


def find_hub():
    hubs = [t for t in ec2.describe_transit_gateways()["TransitGateways"]
            if tag(t, "Name") == "saa-hub" and t.get("State") not in ("deleting", "deleted")]
    if not hubs:
        fail("No transit gateway tagged Name = saa-hub. Run Apply and fix any errors it reports.")
    return hubs[0]


def vpc_ids():
    found = {}
    for vpc in ec2.describe_vpcs()["Vpcs"]:
        name = tag(vpc, "Name")
        if name and name.startswith("saa-") and name[4:] in VPCS:
            found[name[4:]] = vpc["VpcId"]
    missing = set(VPCS) - set(found)
    expect(not missing, f"VPC(s) {', '.join(sorted(missing))} do not exist. Run Apply.")
    return found


def attachments(hub_id):
    """{vpc name: attachment ID} for available VPC attachments of the hub."""
    ids = vpc_ids()
    by_vpc = {v: k for k, v in ids.items()}
    found = {}
    for att in ec2.describe_transit_gateway_vpc_attachments()["TransitGatewayVpcAttachments"]:
        live = att.get("State") not in ("deleting", "deleted", "failed")
        if att["TransitGatewayId"] == hub_id and live and att["VpcId"] in by_vpc:
            found[by_vpc[att["VpcId"]]] = att
    missing = set(VPCS) - set(found)
    expect(not missing, f"VPC(s) {', '.join(sorted(missing))} are not attached to saa-hub.")
    return found


def route_tables(hub_id):
    tables = ec2.describe_transit_gateway_route_tables(
        Filters=[{"Name": "transit-gateway-id", "Values": [hub_id]}])["TransitGatewayRouteTables"]
    return [t for t in tables if t.get("State") not in ("deleting", "deleted")]


def associated_tables(hub_id):
    """{attachment ID: route table} for every association of the hub's route tables."""
    result = {}
    for table in route_tables(hub_id):
        assocs = ec2.get_transit_gateway_route_table_associations(
            TransitGatewayRouteTableId=table["TransitGatewayRouteTableId"])["Associations"]
        for assoc in assocs:
            if assoc.get("State") in ("associating", "associated"):
                result[assoc["TransitGatewayAttachmentId"]] = table
    return result


def table_name(table):
    return tag(table, "Name") or table["TransitGatewayRouteTableId"]


def next_hop(table, destination_ip):
    """The attachment a table sends an address to (longest prefix match), or None."""
    routes = ec2.search_transit_gateway_routes(
        TransitGatewayRouteTableId=table["TransitGatewayRouteTableId"],
        Filters=[{"Name": "state", "Values": ["active", "blackhole"]}])["Routes"]
    best, best_len = None, -1
    for route in routes:
        network = ipaddress.ip_network(route["DestinationCidrBlock"])
        if ipaddress.ip_address(destination_ip) in network and network.prefixlen > best_len:
            best, best_len = route, network.prefixlen
    if not best or best.get("State") == "blackhole":
        return None
    hops = best.get("TransitGatewayAttachments", [])
    return hops[0]["TransitGatewayAttachmentId"] if hops else None


def path(src, dst, atts, tables):
    """(reachable, explanation) for traffic from VPC src to VPC dst through the hub."""
    src_att = atts[src]["TransitGatewayAttachmentId"]
    table = tables.get(src_att)
    if not table:
        return False, f"the {src} attachment is not associated with any route table"
    sample = str(next(ipaddress.ip_network(VPCS[dst]).hosts()))
    hop = next_hop(table, sample)
    if hop != atts[dst]["TransitGatewayAttachmentId"]:
        return False, f"{table_name(table)} (used by {src}) has no route to {VPCS[dst]}"
    return True, f"{table_name(table)} (used by {src}) routes {VPCS[dst]} to the {dst} attachment"


step = sys.argv[1]

if step == "hub":
    hub = find_hub()
    options = hub.get("Options", {})
    expect(options.get("DefaultRouteTableAssociation") == "disable",
           "Default route table association is on, so new attachments join one shared routing domain.")
    expect(options.get("DefaultRouteTablePropagation") == "disable",
           "Default route table propagation is on, so every attachment would learn every VPC's routes.")
    atts = attachments(hub["TransitGatewayId"])
    for name, att in atts.items():
        subnets = ec2.describe_subnets(SubnetIds=att["SubnetIds"])["Subnets"]
        zones = {s["AvailabilityZone"] for s in subnets}
        expect(len(zones) >= 2, f"The {name} attachment uses subnets in {len(zones)} AZ; use two for high availability.")
    print("saa-hub has no default route table, and all three VPCs are attached in two AZs")

elif step == "associations":
    hub = find_hub()
    atts = attachments(hub["TransitGatewayId"])
    tables = associated_tables(hub["TransitGatewayId"])
    for name in ("prod", "dev", "shared"):
        table = tables.get(atts[name]["TransitGatewayAttachmentId"])
        expect(table, f"The {name} attachment is not associated with a transit gateway route table.")
    spokes = {table_name(tables[atts[n]["TransitGatewayAttachmentId"]]) for n in ("prod", "dev")}
    shared = table_name(tables[atts["shared"]["TransitGatewayAttachmentId"]])
    expect(len(spokes) == 1, f"prod and dev use different route tables ({', '.join(sorted(spokes))}); "
           "as spokes with the same rules they should share one.")
    expect(shared not in spokes, f"shared services uses the same route table as the spokes ({shared}). "
           "It needs its own, which learns both spokes.")
    print(f"prod and dev use {spokes.pop()}; shared services uses {shared}")

elif step in ("reach", "isolation"):
    hub = find_hub()
    atts = attachments(hub["TransitGatewayId"])
    tables = associated_tables(hub["TransitGatewayId"])
    if step == "reach":
        for src, dst in (("prod", "shared"), ("shared", "prod"), ("dev", "shared"), ("shared", "dev")):
            ok, why = path(src, dst, atts, tables)
            expect(ok, f"{src} cannot reach {dst}: {why}.")
        print("prod and dev reach shared services, and shared services reaches both")
    else:
        reach_any = any(path(s, d, atts, tables)[0] for s, d in (("prod", "shared"), ("dev", "shared")))
        expect(reach_any, "Nothing is routed through the hub yet, so isolation proves nothing. Finish the routing first.")
        for src, dst in (("prod", "dev"), ("dev", "prod")):
            ok, why = path(src, dst, atts, tables)
            expect(not ok, f"{src} can reach {dst}: {why}. Spokes must not learn each other's routes.")
        print("prod and dev cannot reach each other")

elif step == "vpc-routes":
    wanted = {"prod": {"shared"}, "dev": {"shared"}, "shared": {"prod", "dev"}}
    ids = vpc_ids()
    for name, destinations in wanted.items():
        tables = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [ids[name]]}])["RouteTables"]
        cidrs = {r.get("DestinationCidrBlock") for t in tables for r in t.get("Routes", [])
                 if r.get("GatewayId") != "local"}
        for dst in destinations:
            expect(VPCS[dst] in cidrs, f"The {name} VPC has no route for {VPCS[dst]} ({dst}) towards the hub.")
        for dst in set(VPCS) - destinations - {name}:
            expect(VPCS[dst] not in cidrs, f"The {name} VPC routes {VPCS[dst]} ({dst}) to the hub; it should not.")
    print("Each VPC sends only the CIDRs it may reach to the hub")

else:
    fail(f"Unknown step {step}")
