"""Checks for the capstone review of the order platform.

Usage: check.py access|least-privilege|imds|encryption|public|multi-az|recovery|scaling|endpoints|lifecycle
"""

import json
import sys
from urllib.parse import unquote

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

VPC_NAME = "saa-orders"
APP_SG = "saa-orders-app"
ALB_SG = "saa-orders-alb"
ROLE = "saa-orders-app"
TEMPLATE = "saa-orders-app"
GROUP = "saa-orders-app"
TABLE = "saa-orders"
BUCKET = "saa-orders-receipts"
QUEUE = "saa-orders-jobs"
REGION = "us-east-1"
ADMIN_POLICIES = ("AdministratorAccess", "PowerUserAccess", "IAMFullAccess")

ec2 = aws("ec2")
s3 = aws("s3")
sqs = aws("sqs")
ddb = aws("dynamodb")
kms = aws("kms")
autoscaling = aws("autoscaling")


def as_list(value):
    return value if isinstance(value, list) else [value]


def document(raw):
    return json.loads(unquote(raw)) if isinstance(raw, str) else raw


def vpc_id():
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [VPC_NAME]}])["Vpcs"]
    expect(vpcs, f"No VPC tagged Name = {VPC_NAME}. Run Apply and fix any errors it reports.")
    return vpcs[0]["VpcId"]


def security_group(name):
    groups = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [name]},
                                                   {"Name": "vpc-id", "Values": [vpc_id()]}])["SecurityGroups"]
    expect(groups, f"No security group named {name}. Run Apply and fix any errors it reports.")
    return groups[0]


def table():
    try:
        return ddb.describe_table(TableName=TABLE)["Table"]
    except ClientError:
        fail(f"No table named {TABLE}. Run Apply and fix any errors it reports.")


def queue():
    try:
        url = sqs.get_queue_url(QueueName=QUEUE)["QueueUrl"]
    except ClientError:
        fail(f"No queue named {QUEUE}. Run Apply and fix any errors it reports.")
    return url, sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]


def customer_key(key_id, what):
    expect(key_id, f"{what} isn't encrypted with a KMS key of the team's own.")
    try:
        key = kms.describe_key(KeyId=key_id)["KeyMetadata"]
    except ClientError:
        fail(f"The key of {what} doesn't exist. Run Apply and fix any errors it reports.")
    expect(key.get("KeyManager") == "CUSTOMER", f"{what} uses an AWS managed key. Use a customer managed key, whose "
           "policy and rotation the team controls.")
    return key["Arn"]


def app_subnets():
    """The app subnets, each with the route table it's associated with (or None)."""
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id()]},
                                            {"Name": "tag:Name", "Values": ["saa-orders-app-*"]}])["Subnets"]
    expect(subnets, "No subnets tagged Name = saa-orders-app-*. Run Apply and fix any errors it reports.")
    pairs = []
    for subnet in subnets:
        found = ec2.describe_route_tables(Filters=[{"Name": "association.subnet-id",
                                                    "Values": [subnet["SubnetId"]]}])["RouteTables"]
        pairs.append((subnet, found[0] if found else None))
    return pairs


def group():
    groups = autoscaling.describe_auto_scaling_groups(AutoScalingGroupNames=[GROUP])["AutoScalingGroups"]
    expect(groups, f"No Auto Scaling group named {GROUP}. Run Apply and fix any errors it reports.")
    return groups[0]


def lifecycle_rules():
    try:
        rules = s3.get_bucket_lifecycle_configuration(Bucket=BUCKET).get("Rules", [])
    except ClientError:
        fail(f"{BUCKET} has no lifecycle configuration.")
    return [r for r in rules if r.get("Status") == "Enabled" and not r.get("Prefix")
            and not {k: v for k, v in (r.get("Filter") or {}).items() if v}]


step = sys.argv[1] if len(sys.argv) > 1 else ""

if step == "access":
    app, alb = security_group(APP_SG), security_group(ALB_SG)
    from_alb = False
    for permission in app.get("IpPermissions", []):
        ports = f"port {permission.get('FromPort', 'all')}" if permission.get("FromPort") == permission.get(
            "ToPort") else f"ports {permission.get('FromPort')}-{permission.get('ToPort')}"
        open_to = [r["CidrIp"] for r in permission.get("IpRanges", [])] + \
            [r["CidrIpv6"] for r in permission.get("Ipv6Ranges", [])]
        expect(not open_to, f"{APP_SG} allows {ports} from {', '.join(open_to)}. Only the load balancer should reach "
               "the servers.")
        expect(permission.get("FromPort") != 22, f"{APP_SG} still allows SSH. Remove it: administrators can use "
               "Systems Manager Session Manager.")
        if permission.get("FromPort") == 8080 and any(pair.get("GroupId") == alb["GroupId"]
                                                       for pair in permission.get("UserIdGroupPairs", [])):
            from_alb = True
    expect(from_alb, f"{APP_SG} should allow port 8080 from the load balancer's security group {ALB_SG}.")
    print(f"Only {ALB_SG} can reach the servers, on port 8080; no SSH")

elif step == "least-privilege":
    iam = aws("iam")
    try:
        iam.get_role(RoleName=ROLE)
    except ClientError:
        fail(f"No role named {ROLE}. Run Apply and fix any errors it reports.")
    for attached in iam.list_attached_role_policies(RoleName=ROLE)["AttachedPolicies"]:
        expect(attached["PolicyName"] not in ADMIN_POLICIES and not attached["PolicyName"].endswith("FullAccess"),
               f"{ROLE} has the managed policy {attached['PolicyName']}, which grants far more than the API needs.")
    table_arn = table()["TableArn"]
    _, attributes = queue()
    allowed = {table_arn, f"{table_arn}/index/*", f"arn:aws:s3:::{BUCKET}", f"arn:aws:s3:::{BUCKET}/*",
               attributes["QueueArn"]}
    key_arns = {key["KeyArn"] for page in kms.get_paginator("list_keys").paginate() for key in page["Keys"]}
    grants = []
    for name in iam.list_role_policies(RoleName=ROLE)["PolicyNames"]:
        policy = document(iam.get_role_policy(RoleName=ROLE, PolicyName=name)["PolicyDocument"])
        for statement in as_list(policy.get("Statement", [])):
            if statement.get("Effect") != "Allow":
                continue
            expect("NotAction" not in statement and "NotResource" not in statement, f"The policy {name} uses "
                   "NotAction or NotResource in an Allow statement, which grants everything it doesn't list.")
            written = as_list(statement.get("Action", []))
            wildcards = [a for a in written if "*" in a]
            expect(not wildcards, f"The policy {name} allows {', '.join(wildcards)}. List the actions the API uses "
                   "instead.")
            actions = [a.lower() for a in written]
            resources = as_list(statement.get("Resource", []))
            expect("*" not in resources, f"The policy {name} allows {', '.join(written)} on every resource (\"*\"). "
                   "Name the table, bucket, queue and key.")
            for resource in resources:
                expect(resource in allowed or resource in key_arns, f"The policy {name} grants access to {resource}, "
                       "which the order API doesn't use.")
            grants.extend((a, r) for a in actions for r in resources)
    needed = [("dynamodb:putitem", table_arn, "write orders to the table"),
              ("s3:putobject", f"arn:aws:s3:::{BUCKET}/*", "store receipts in the bucket"),
              ("sqs:receivemessage", attributes["QueueArn"], "receive jobs from the queue"),
              ("kms:generatedatakey", None, "encrypt receipts and jobs with the team's key")]
    for action, resource, purpose in needed:
        expect(any(a == action and (resource is None or r == resource) for a, r in grants),
               f"The role can't {purpose} ({action} on {resource or 'the key'}).")
    print(f"{ROLE} can use exactly its table, receipts, queue and key")

elif step == "imds":
    try:
        version = ec2.describe_launch_template_versions(LaunchTemplateName=TEMPLATE,
                                                        Versions=["$Latest"])["LaunchTemplateVersions"][0]
    except ClientError:
        fail(f"No launch template named {TEMPLATE}. Run Apply and fix any errors it reports.")
    tokens = version["LaunchTemplateData"].get("MetadataOptions", {}).get("HttpTokens")
    expect(tokens == "required", f"The launch template allows IMDSv1 (http_tokens = {tokens!r}). Require IMDSv2 "
           "tokens, so an SSRF bug can't read the instance's credentials.")
    print("New servers accept only IMDSv2")

elif step == "encryption":
    item = table()
    sse = item.get("SSEDescription") or {}
    expect(sse.get("Status") in ("ENABLED", "UPDATING") and sse.get("SSEType") == "KMS",
           f"{TABLE} uses the default AWS owned key. Encrypt it with the team's customer managed key.")
    team_key = customer_key(sse.get("KMSMasterKeyArn"), TABLE)
    expect(kms.get_key_rotation_status(KeyId=team_key).get("KeyRotationEnabled"), "Turn on automatic rotation for "
           "the team's key (enable_key_rotation = true).")
    try:
        rule = s3.get_bucket_encryption(Bucket=BUCKET)["ServerSideEncryptionConfiguration"]["Rules"][0]
    except ClientError:
        fail(f"{BUCKET} has no default encryption configuration.")
    default = rule.get("ApplyServerSideEncryptionByDefault", {})
    expect(default.get("SSEAlgorithm") == "aws:kms", f"{BUCKET} encrypts with {default.get('SSEAlgorithm')}. Use "
           "SSE-KMS with the team's key.")
    expect(customer_key(default.get("KMSMasterKeyID"), BUCKET) == team_key,
           f"{BUCKET} and {TABLE} should use the same team key.")
    expect(rule.get("BucketKeyEnabled"), f"Turn on the S3 Bucket Key for {BUCKET}: without it, every object "
           "request calls KMS, which costs money and can hit KMS quotas.")
    try:
        policy = document(s3.get_bucket_policy(Bucket=BUCKET)["Policy"])
    except ClientError:
        fail(f"{BUCKET} has no bucket policy that requires TLS.")
    denies_http = any(
        statement.get("Effect") == "Deny"
        and str((statement.get("Condition") or {}).get("Bool", {}).get("aws:SecureTransport", "")).lower() == "false"
        for statement in as_list(policy.get("Statement", [])))
    expect(denies_http, f"The policy of {BUCKET} should deny requests whose aws:SecureTransport is false.")
    _, attributes = queue()
    expect(customer_key(attributes.get("KmsMasterKeyId"), QUEUE) == team_key,
           f"{QUEUE} should be encrypted with the same team key.")
    dlq_arn = json.loads(attributes.get("RedrivePolicy") or "{}").get("deadLetterTargetArn")
    if dlq_arn:
        dlq_name = dlq_arn.rsplit(":", 1)[-1]
        dlq = sqs.get_queue_attributes(QueueUrl=sqs.get_queue_url(QueueName=dlq_name)["QueueUrl"],
                                       AttributeNames=["KmsMasterKeyId"])["Attributes"]
        expect(customer_key(dlq.get("KmsMasterKeyId"), dlq_name) == team_key,
               f"{dlq_name} holds the same jobs, so encrypt it with the same team key.")
    print(f"{TABLE}, {BUCKET} and {QUEUE} are encrypted with the team's key, and {BUCKET} refuses plain HTTP")

elif step == "public":
    try:
        block = s3.get_public_access_block(Bucket=BUCKET)["PublicAccessBlockConfiguration"]
    except ClientError:
        fail(f"{BUCKET} has no Block Public Access settings of its own.")
    try:
        policy = document(s3.get_bucket_policy(Bucket=BUCKET)["Policy"])
    except ClientError:
        policy = {}
    for statement in as_list(policy.get("Statement", [])):
        principal = statement.get("Principal")
        anyone = principal == "*" or (isinstance(principal, dict) and "*" in as_list(principal.get("AWS", [])))
        expect(not (statement.get("Effect") == "Allow" and anyone and not statement.get("Condition")),
               f"The bucket policy of {BUCKET} still allows {', '.join(as_list(statement.get('Action', [])))} to "
               f"anyone (statement {statement.get('Sid') or 'without a Sid'}). Remove that statement.")
    off = [name for name, value in block.items() if not value]
    expect(not off, f"Block Public Access on {BUCKET} has {', '.join(off)} turned off.")
    print(f"{BUCKET} grants nothing to the public and blocks every form of public access")

elif step == "multi-az":
    asg = group()
    subnet_ids = [s for s in asg.get("VPCZoneIdentifier", "").split(",") if s]
    subnets = ec2.describe_subnets(SubnetIds=subnet_ids)["Subnets"] if subnet_ids else []
    zones = sorted({s["AvailabilityZone"] for s in subnets})
    expect(len(zones) >= 2, f"{GROUP} launches servers only in {', '.join(zones) or 'no subnet'}. Use the app subnets "
           "in both AZs.")
    expect(asg["MinSize"] >= 2, f"{GROUP} can shrink to {asg['MinSize']} server. Keep at least 2, one per AZ.")
    expect(asg.get("HealthCheckType") == "ELB", f"{GROUP} replaces only servers that stop running. Use the load "
           "balancer's health checks (health_check_type = \"ELB\") to replace servers that stop answering.")
    for subnet, route_table in app_subnets():
        zone = subnet["AvailabilityZone"]
        routes = (route_table or {}).get("Routes", [])
        nat_ids = [r["NatGatewayId"] for r in routes
                   if r.get("DestinationCidrBlock") == "0.0.0.0/0" and r.get("NatGatewayId")]
        expect(nat_ids, f"The app subnet in {zone} has no default route to a NAT gateway.")
        nat = ec2.describe_nat_gateways(NatGatewayIds=nat_ids[:1])["NatGateways"][0]
        nat_zone = ec2.describe_subnets(SubnetIds=[nat["SubnetId"]])["Subnets"][0]["AvailabilityZone"]
        expect(nat_zone == zone, f"The app subnet in {zone} reaches the internet through the NAT gateway in "
               f"{nat_zone}: losing {nat_zone} would cut off both AZs, and the traffic pays for crossing AZs. Give "
               "each AZ its own NAT gateway.")
    print(f"{GROUP} keeps at least 2 servers across {' and '.join(zones)}, replaces unhealthy ones, and each AZ "
          "has its own NAT gateway")

elif step == "recovery":
    status = ddb.describe_continuous_backups(TableName=TABLE)["ContinuousBackupsDescription"]
    pitr = status.get("PointInTimeRecoveryDescription", {}).get("PointInTimeRecoveryStatus")
    expect(pitr == "ENABLED", f"Turn on point-in-time recovery for {TABLE}, so a bad deployment's writes can be "
           "undone.")
    versioning = s3.get_bucket_versioning(Bucket=BUCKET).get("Status")
    expect(versioning == "Enabled", f"Turn on versioning for {BUCKET}, so overwritten or deleted receipts can be "
           "recovered.")
    _, attributes = queue()
    redrive = json.loads(attributes.get("RedrivePolicy") or "{}")
    expect(redrive.get("deadLetterTargetArn"), f"{QUEUE} has no dead-letter queue: a job that always fails is "
           "retried until it expires.")
    expect(1 <= int(redrive.get("maxReceiveCount", 0)) <= 5, f"Move failing jobs to the dead-letter queue after at "
           f"most 5 attempts, not {redrive.get('maxReceiveCount')}.")
    dlq_name = redrive["deadLetterTargetArn"].rsplit(":", 1)[-1]
    dlq_url = sqs.get_queue_url(QueueName=dlq_name)["QueueUrl"]
    retention = int(sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["MessageRetentionPeriod"])[
        "Attributes"]["MessageRetentionPeriod"])
    expect(retention == 1209600, f"{dlq_name} keeps messages for {retention // 86400} days. Keep them 14 days, the "
           "maximum, to investigate.")
    print(f"{TABLE} has point-in-time recovery, {BUCKET} keeps versions, and failing jobs land in {dlq_name}")

elif step == "scaling":
    group()
    policies = autoscaling.describe_policies(AutoScalingGroupName=GROUP)["ScalingPolicies"]
    tracking = [p["TargetTrackingConfiguration"] for p in policies if p["PolicyType"] == "TargetTrackingScaling"]
    expect(tracking, f"{GROUP} has no target tracking scaling policy, so it stays the same size at peak time.")
    specs = [(c, c.get("PredefinedMetricSpecification") or {}) for c in tracking]
    by_requests = [(c, s) for c, s in specs if s.get("PredefinedMetricType") == "ALBRequestCountPerTarget"]
    expect(by_requests, f"{GROUP} tracks {', '.join(str(s.get('PredefinedMetricType')) for _, s in specs)}. Track "
           "ALBRequestCountPerTarget instead: the load test showed the servers slow down at about 1,500 requests a minute, "
           "long before their CPU is busy.")
    config, spec = by_requests[0]
    expect("targetgroup/saa-orders-app/" in spec.get("ResourceLabel", ""), "The policy's resource label should name "
           "the load balancer and the saa-orders-app target group, joined by a slash.")
    expect(config.get("TargetValue") == 1000, f"The policy keeps {config.get('TargetValue')} requests a minute on "
           "each server; the team chose 1,000.")
    expect(not config.get("DisableScaleIn"), "Let the policy scale in too, so quiet hours cost less.")
    print(f"{GROUP} grows and shrinks to keep about 1,000 requests a minute on each server")

elif step == "endpoints":
    tables = {table["RouteTableId"] for _, table in app_subnets() if table}
    expect(tables, "The app subnets have no route tables of their own. Run Apply and fix any errors it reports.")
    endpoints = ec2.describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [vpc_id()]}])["VpcEndpoints"]
    for service in ("s3", "dynamodb"):
        name = f"com.amazonaws.{REGION}.{service}"
        found = [e for e in endpoints if e["ServiceName"] == name and e.get("VpcEndpointType") == "Gateway"
                 and e.get("State", "available").lower() not in ("deleted", "deleting")]
        expect(found, f"No gateway endpoint for {service} in the VPC.")
        missing = sorted(tables - set(found[0].get("RouteTableIds", [])))
        expect(not missing, f"The {service} gateway endpoint isn't associated with the app route table "
               f"{', '.join(missing)}, so that subnet's {service} traffic still goes through a NAT gateway.")
    print("S3 and DynamoDB traffic from the app subnets uses free gateway endpoints")

elif step == "lifecycle":
    rules = lifecycle_rules()
    expect(rules, f"{BUCKET} has no enabled lifecycle rule for all objects (use an empty filter).")
    transitions = {t.get("StorageClass"): t.get("Days") for r in rules for t in r.get("Transitions", [])}
    expect(transitions.get("STANDARD_IA") == 30, f"Receipts should move to STANDARD_IA after 30 days; found "
           f"{transitions or 'no transitions'}.")
    noncurrent = next((r["NoncurrentVersionExpiration"] for r in rules if r.get("NoncurrentVersionExpiration")), {})
    expect(noncurrent.get("NoncurrentDays") == 30, "Delete noncurrent versions 30 days after they're replaced.")
    aborts = next((r["AbortIncompleteMultipartUpload"] for r in rules if r.get("AbortIncompleteMultipartUpload")), {})
    expect(aborts.get("DaysAfterInitiation") == 7, "Abort incomplete multipart uploads after 7 days.")
    print(f"{BUCKET}: Standard-IA after 30 days, old versions deleted after 30 days, failed uploads after 7")

else:
    fail(f"Unknown step {step!r}. {__doc__}")
