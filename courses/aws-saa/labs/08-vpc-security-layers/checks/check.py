"""Checks for the VPC security layers lab.

Usage: check.py alb|app|db|admin-ports|nacl|flow-logs
"""

import ipaddress
import sys

from cloudlearn.checks import aws, expect, fail

VPC_NAME = "saa-security-layers"
APP_CIDRS = ("10.30.10.0/24", "10.30.11.0/24")
FLOW_LOG_BUCKET = "saa-vpc-flow-logs"

ec2 = aws("ec2")


def tag(resource, key):
    return next((t["Value"] for t in resource.get("Tags", []) if t["Key"] == key), None)


def find_vpc():
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [VPC_NAME]}])["Vpcs"]
    if not vpcs:
        fail(f"No VPC tagged Name = {VPC_NAME}. Run Apply and fix any errors it reports.")
    return vpcs[0]["VpcId"]


def groups():
    vpc_id = find_vpc()
    found = ec2.describe_security_groups(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["SecurityGroups"]
    return {group["GroupName"]: group for group in found}


def group(name):
    found = groups().get(name)
    expect(found, f"Security group {name} does not exist. Run Apply and fix any errors it reports.")
    return found


def rules(permissions):
    """Flatten IpPermissions into (protocol, from, to, source) tuples; source is a CIDR or a group ID."""
    flat = []
    for perm in permissions:
        proto, low, high = perm.get("IpProtocol"), perm.get("FromPort"), perm.get("ToPort")
        for r in perm.get("IpRanges", []):
            flat.append((proto, low, high, r["CidrIp"]))
        for r in perm.get("Ipv6Ranges", []):
            flat.append((proto, low, high, r["CidrIpv6"]))
        for r in perm.get("UserIdGroupPairs", []):
            flat.append((proto, low, high, r["GroupId"]))
        for r in perm.get("PrefixListIds", []):
            flat.append((proto, low, high, r["PrefixListId"]))
    return flat


def describe(rule):
    proto, low, high, source = rule
    ports = "all ports" if proto == "-1" else (f"port {low}" if low == high else f"ports {low}-{high}")
    return f"{'all traffic' if proto == '-1' else proto} {ports} from/to {source}"


def only_rule(name, direction, expected, wanted):
    permissions = group(name)["IpPermissions" if direction == "in" else "IpPermissionsEgress"]
    found = rules(permissions)
    expect(expected in found, f"{name} has no {direction}bound rule for {wanted}.")
    extra = [describe(r) for r in found if r != expected]
    expect(not extra, f"{name} has extra {direction}bound rules: {'; '.join(extra)}.")


def nacl_decision(entries, egress, protocol, port, address):
    """First matching rule in number order decides; unmatched traffic is denied."""
    for entry in sorted((e for e in entries if e["Egress"] == egress), key=lambda e: e["RuleNumber"]):
        if "CidrBlock" not in entry:
            continue
        if ipaddress.ip_address(address) not in ipaddress.ip_network(entry["CidrBlock"]):
            continue
        if entry["Protocol"] not in ("-1", protocol):
            continue
        port_range = entry.get("PortRange")
        if entry["Protocol"] != "-1" and port_range and not (port_range["From"] <= port <= port_range["To"]):
            continue
        return entry["RuleAction"]
    return "deny"


step = sys.argv[1]

if step == "alb":
    only_rule("saa-alb", "in", ("tcp", 443, 443, "0.0.0.0/0"), "HTTPS (443) from 0.0.0.0/0")
    print("The load balancer accepts only HTTPS from the internet")

elif step == "app":
    alb_id = group("saa-alb")["GroupId"]
    only_rule("saa-app", "in", ("tcp", 8080, 8080, alb_id), "port 8080 from the saa-alb security group")
    print("App servers accept only port 8080 from the load balancer's security group")

elif step == "db":
    app_id = group("saa-app")["GroupId"]
    only_rule("saa-db", "in", ("tcp", 5432, 5432, app_id), "port 5432 from the saa-app security group")
    egress = rules(group("saa-db")["IpPermissionsEgress"])
    expect(not egress, f"saa-db still has outbound rules ({'; '.join(describe(r) for r in egress)}). "
           "The database starts no connections of its own.")
    print("The database accepts only PostgreSQL from the app servers and has no outbound rules")

elif step == "admin-ports":
    for name, sg in groups().items():
        for rule in rules(sg["IpPermissions"]):
            proto, low, high, source = rule
            if source not in ("0.0.0.0/0", "::/0"):
                continue
            for port, label in ((22, "SSH"), (3389, "RDP")):
                covered = proto == "-1" or (low is not None and low <= port <= high)
                expect(not covered, f"{name} allows {label} from the internet ({describe(rule)}). "
                       "Use Session Manager instead of open admin ports.")
    print("No security group opens SSH or RDP to the internet")

elif step == "nacl":
    vpc_id = find_vpc()
    acls = ec2.describe_network_acls(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["NetworkAcls"]
    acl = next((a for a in acls if tag(a, "Name") == "saa-data"), None)
    expect(acl, "No network ACL tagged Name = saa-data in the VPC.")
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["Subnets"]
    data_ids = {s["SubnetId"] for s in subnets if tag(s, "Tier") == "data"}
    associated = {a["SubnetId"] for a in acl.get("Associations", [])}
    expect(data_ids and data_ids <= associated, "saa-data is not associated with both data subnets.")
    entries = acl["Entries"]
    probes = [
        (False, 5432, "10.30.10.25", "allow", "PostgreSQL from app subnet a"),
        (False, 5432, "10.30.11.25", "allow", "PostgreSQL from app subnet b"),
        (True, 49152, "10.30.10.25", "allow", "replies to app subnet a on an ephemeral port"),
        (True, 33000, "10.30.11.25", "allow", "replies to app subnet b on an ephemeral port"),
        (False, 5432, "10.30.0.25", "deny", "PostgreSQL from a public subnet"),
        (False, 22, "10.30.10.25", "deny", "SSH from an app subnet"),
        (False, 5432, "203.0.113.9", "deny", "PostgreSQL from the internet"),
        (True, 443, "198.51.100.7", "deny", "HTTPS to the internet"),
    ]
    for egress, port, address, wanted, label in probes:
        got = nacl_decision(entries, egress, "6", port, address)
        expect(got == wanted, f"The data NACL would {got} {label} ({address}, TCP {port}); it should {wanted} it.")
    print("The data NACL admits only PostgreSQL from the app subnets, and the replies")

elif step == "flow-logs":
    vpc_id = find_vpc()
    logs = ec2.describe_flow_logs(Filters=[{"Name": "resource-id", "Values": [vpc_id]}])["FlowLogs"]
    logs = [log for log in logs if log.get("ResourceId") == vpc_id]
    expect(logs, "The VPC has no flow log.")
    to_bucket = [log for log in logs if log.get("LogDestinationType") == "s3"
                 and log.get("LogDestination", "").startswith(f"arn:aws:s3:::{FLOW_LOG_BUCKET}")]
    expect(to_bucket, f"No flow log of the VPC delivers to the S3 bucket {FLOW_LOG_BUCKET}.")
    traffic = to_bucket[0].get("TrafficType")
    expect(traffic == "ALL", f"The flow log records {traffic} traffic; record ALL (accepted and rejected).")
    print(f"The VPC's flow log records all traffic to s3://{FLOW_LOG_BUCKET}")

else:
    fail(f"Unknown step {step}")
