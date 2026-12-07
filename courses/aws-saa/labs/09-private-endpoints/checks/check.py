"""Checks for the private endpoints lab.

Usage: check.py private|gateway|endpoint-policy|bucket-policy|interface|endpoint-sg
"""

import fnmatch
import ipaddress
import json
import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

VPC_NAME = "saa-private-endpoints"
VPC_CIDR = "10.40.0.0/16"
BUCKET = "saa-app-artifacts"
BUCKET_ARN = f"arn:aws:s3:::{BUCKET}"
REGION = "us-east-1"
INTERFACE_SERVICES = ("secretsmanager", "ssm", "ssmmessages", "ec2messages")

ec2 = aws("ec2")
s3 = aws("s3")


def as_list(value):
    return value if isinstance(value, list) else [value]


def tag(resource, key):
    return next((t["Value"] for t in resource.get("Tags", []) if t["Key"] == key), None)


def find_vpc():
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [VPC_NAME]}])["Vpcs"]
    if not vpcs:
        fail(f"No VPC tagged Name = {VPC_NAME}. Run Apply and fix any errors it reports.")
    return vpcs[0]["VpcId"]


def app_subnets(vpc_id):
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["Subnets"]
    return [s for s in subnets if tag(s, "Tier") == "app"]


def endpoints(vpc_id):
    found = ec2.describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["VpcEndpoints"]
    return [e for e in found if e.get("State", "").lower() not in ("deleted", "deleting", "failed", "rejected")]


def s3_gateway(vpc_id):
    for endpoint in endpoints(vpc_id):
        if endpoint["ServiceName"] == f"com.amazonaws.{REGION}.s3" and endpoint["VpcEndpointType"] == "Gateway":
            return endpoint
    fail("The VPC has no gateway endpoint for com.amazonaws.us-east-1.s3.")


def matches(patterns, value, case_sensitive=True):
    for pattern in as_list(patterns):
        if case_sensitive and fnmatch.fnmatchcase(value, pattern):
            return True
        if not case_sensitive and fnmatch.fnmatchcase(value.lower(), pattern.lower()):
            return True
    return False


def condition_holds(condition, context):
    """Supports the string operators; a missing key fails positive tests and passes negated ones."""
    for operator, tests in condition.items():
        for key, values in tests.items():
            present = key in context
            value = context.get(key, "")
            if operator == "StringEquals":
                ok = present and value in as_list(values)
            elif operator == "StringNotEquals":
                ok = not present or value not in as_list(values)
            elif operator == "StringLike":
                ok = present and matches(values, value)
            elif operator == "StringNotLike":
                ok = not present or not matches(values, value)
            else:
                fail(f"The check does not understand the condition operator {operator}; use StringNotEquals.")
            if not ok:
                return False
    return True


def statement_applies(statement, action, resource, context):
    if "Action" in statement:
        action_ok = matches(statement["Action"], action, case_sensitive=False)
    else:
        action_ok = not matches(statement.get("NotAction", []), action, case_sensitive=False)
    if "Resource" in statement:
        resource_ok = matches(statement["Resource"], resource)
    else:
        resource_ok = not matches(statement.get("NotResource", []), resource)
    return action_ok and resource_ok and condition_holds(statement.get("Condition", {}), context)


def decision(statements, action, resource, context):
    """'deny' if an explicit Deny applies, 'allow' if an Allow applies, else 'implicit'."""
    applying = [s for s in statements if statement_applies(s, action, resource, context)]
    if any(s.get("Effect") == "Deny" for s in applying):
        return "deny"
    if any(s.get("Effect") == "Allow" for s in applying):
        return "allow"
    return "implicit"


step = sys.argv[1]

if step == "private":
    vpc_id = find_vpc()
    igws = ec2.describe_internet_gateways(Filters=[{"Name": "attachment.vpc-id", "Values": [vpc_id]}])["InternetGateways"]
    expect(not igws, "An internet gateway is attached to the VPC. The requirement is no internet access at all.")
    nats = [n for n in ec2.describe_nat_gateways(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["NatGateways"]
            if n.get("State") not in ("deleted", "deleting", "failed")]
    expect(not nats, "The VPC has a NAT gateway. Reach AWS services through endpoints instead.")
    tables = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["RouteTables"]
    for table in tables:
        for route in table.get("Routes", []):
            expect(route.get("DestinationCidrBlock") != "0.0.0.0/0",
                   f"Route table {tag(table, 'Name') or table['RouteTableId']} has a 0.0.0.0/0 route.")
    print("The VPC has no path to the internet")

elif step == "gateway":
    vpc_id = find_vpc()
    endpoint = s3_gateway(vpc_id)
    tables = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["RouteTables"]
    subnet_ids = {s["SubnetId"] for s in app_subnets(vpc_id)}
    needed = {t["RouteTableId"] for t in tables
              for a in t.get("Associations", []) if a.get("SubnetId") in subnet_ids}
    missing = needed - set(endpoint.get("RouteTableIds", []))
    expect(not missing, f"The S3 endpoint is not associated with route table(s) {', '.join(sorted(missing))}; "
           "instances in those subnets would not reach S3.")
    print("The S3 gateway endpoint serves both private route tables")

elif step == "endpoint-policy":
    endpoint = s3_gateway(find_vpc())
    raw = endpoint.get("PolicyDocument")
    expect(raw, "The S3 endpoint has no policy, so it allows full access to every bucket.")
    statements = as_list(json.loads(raw).get("Statement", []))
    for action, resource in (("s3:GetObject", f"{BUCKET_ARN}/builds/app.zip"),
                             ("s3:PutObject", f"{BUCKET_ARN}/reports/today.csv"),
                             ("s3:ListBucket", BUCKET_ARN)):
        expect(decision(statements, action, resource, {}) == "allow",
               f"The endpoint policy does not allow {action} on {resource}.")
    for action, resource in (("s3:PutObject", "arn:aws:s3:::someone-elses-bucket/stolen.csv"),
                             ("s3:GetObject", "arn:aws:s3:::someone-elses-bucket/tool.sh"),
                             ("s3:DeleteBucket", BUCKET_ARN)):
        expect(decision(statements, action, resource, {}) != "allow",
               f"The endpoint policy allows {action} on {resource}. Allow only what the app needs on {BUCKET}.")
    print(f"The endpoint allows the app's actions on {BUCKET} and nothing else")

elif step == "bucket-policy":
    endpoint = s3_gateway(find_vpc())
    try:
        policy = json.loads(s3.get_bucket_policy(Bucket=BUCKET)["Policy"])
    except ClientError as exc:
        fail(f"{BUCKET} has no bucket policy ({exc.response.get('Error', {}).get('Code', '')}).")
    statements = as_list(policy.get("Statement", []))
    inside = {"aws:SourceVpce": endpoint["VpcEndpointId"], "aws:SourceVpc": endpoint["VpcId"]}
    outside = {}
    for action in ("s3:GetObject", "s3:PutObject"):
        resource = f"{BUCKET_ARN}/builds/app.zip"
        expect(decision(statements, action, resource, outside) == "deny",
               f"{action} from outside the endpoint is not denied. Deny it unless aws:SourceVpce is the endpoint ID.")
        expect(decision(statements, action, resource, inside) != "deny",
               f"{action} through the endpoint is denied too.")
    for action in ("s3:GetBucketPolicy", "s3:PutBucketPolicy"):
        expect(decision(statements, action, BUCKET_ARN, outside) != "deny",
               f"{action} from outside the endpoint is denied, which would lock administrators (and Terraform) "
               "out of the bucket. Deny only object actions.")
    print("Objects can only be read and written through the endpoint; administration still works")

elif step == "interface":
    vpc_id = find_vpc()
    subnet_ids = {s["SubnetId"] for s in app_subnets(vpc_id)}
    by_service = {e["ServiceName"]: e for e in endpoints(vpc_id) if e["VpcEndpointType"] == "Interface"}
    for service in INTERFACE_SERVICES:
        endpoint = by_service.get(f"com.amazonaws.{REGION}.{service}")
        expect(endpoint, f"No interface endpoint for {service}.")
        missing = subnet_ids - set(endpoint.get("SubnetIds", []))
        expect(not missing, f"The {service} endpoint is not in every app subnet, so one AZ depends on the other.")
        expect(endpoint.get("PrivateDnsEnabled"), f"Private DNS is off for the {service} endpoint, so the SDK "
               "would still resolve the public service address.")
    print("Interface endpoints for Secrets Manager and Session Manager in both AZs, with private DNS")

elif step == "endpoint-sg":
    vpc_id = find_vpc()
    interface = [e for e in endpoints(vpc_id) if e["VpcEndpointType"] == "Interface"]
    expect(interface, "No interface endpoints yet.")
    group_ids = {g["GroupId"] for e in interface for g in e.get("Groups", [])}
    expect(group_ids, "The interface endpoints have no security group.")
    groups = ec2.describe_security_groups(GroupIds=sorted(group_ids))["SecurityGroups"]
    named = [g for g in groups if g["GroupName"] == "saa-endpoints"]
    expect(named, "The interface endpoints do not use the saa-endpoints security group.")
    vpc_net = ipaddress.ip_network(VPC_CIDR)
    for group in groups:
        rules = group["IpPermissions"]
        expect(rules, f"{group['GroupName']} has no inbound rules; nothing could reach the endpoints.")
        for perm in rules:
            ports = (perm.get("IpProtocol"), perm.get("FromPort"), perm.get("ToPort"))
            expect(ports == ("tcp", 443, 443), f"{group['GroupName']} allows {ports}; the endpoints need only TCP 443.")
            for r in perm.get("IpRanges", []):
                expect(ipaddress.ip_network(r["CidrIp"]).subnet_of(vpc_net),
                       f"{group['GroupName']} allows {r['CidrIp']}, which is outside the VPC.")
    print("Endpoints accept only HTTPS from inside the VPC")

else:
    fail(f"Unknown step {step}")
