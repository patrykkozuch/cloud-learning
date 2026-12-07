"""Checks for the secure ML data challenge.

Usage: check.py key|bucket|bucket-policy|training-role|network|data-scientist

The policy checks ask the IAM policy simulator what your policies allow, so any correct way of
writing them passes. The simulator evaluates identity policies only; bucket and endpoint
policies are simulated as identity policies without their Principal element.
"""

import json
import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

BUCKET = "fraud-training-data"
ALIAS = "alias/fraud-training-data"
TRAINING_ROLE = "fraud-training"
SCIENTIST_ROLE = "fraud-data-scientist"
VPC_NAME = "ml-private"
ALLOW_ALL = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]}

step = sys.argv[1]
iam = aws("iam")


def account() -> str:
    return aws("sts").get_caller_identity()["Account"]


def region() -> str:
    return aws("s3").meta.region_name or "us-east-1"


def key_arn() -> str:
    try:
        return aws("kms").describe_key(KeyId=ALIAS)["KeyMetadata"]["Arn"]
    except ClientError:
        fail(f"There is no KMS key with the alias {ALIAS}. Requirement 1: create the key and the alias, then **Apply**.")


def entries(context: dict | None) -> list[dict]:
    result = []
    for name, value in (context or {}).items():
        if isinstance(value, bool):
            result.append({"ContextKeyName": name, "ContextKeyValues": [str(value).lower()], "ContextKeyType": "boolean"})
        elif isinstance(value, list):
            result.append({"ContextKeyName": name, "ContextKeyValues": value, "ContextKeyType": "stringList"})
        else:
            result.append({"ContextKeyName": name, "ContextKeyValues": [value], "ContextKeyType": "string"})
    return result


def as_identity_policy(document: str | dict) -> str:
    policy = json.loads(document) if isinstance(document, str) else document
    statements = policy.get("Statement", [])
    statements = [statements] if isinstance(statements, dict) else statements
    stripped = [{k: v for k, v in s.items() if k not in ("Principal", "NotPrincipal")} for s in statements]
    return json.dumps({"Version": "2012-10-17", "Statement": stripped})


def custom(policies: list[str], action: str, resource: str, context: dict | None = None) -> str:
    result = iam.simulate_custom_policy(PolicyInputList=policies, ActionNames=[action], ResourceArns=[resource],
                                        ContextEntries=entries(context))
    return result["EvaluationResults"][0]["EvalDecision"]


def principal(role: str, action: str, resource: str, context: dict | None = None) -> str:
    arn = f"arn:aws:iam::{account()}:role/{role}"
    result = iam.simulate_principal_policy(PolicySourceArn=arn, ActionNames=[action], ResourceArns=[resource],
                                           ContextEntries=entries(context))
    return result["EvaluationResults"][0]["EvalDecision"]


def describe(action: str, resource: str, context: dict | None) -> str:
    text = f"{action} on {resource}"
    if context:
        text += " with " + ", ".join(f"{k}={v}" for k, v in context.items())
    return text


# --------------------------------------------------------------------------- 1. the key


def check_key():
    kms = aws("kms")
    arn = key_arn()
    meta = kms.describe_key(KeyId=arn)["KeyMetadata"]
    expect(meta.get("KeyManager") == "CUSTOMER" and meta.get("KeyState") == "Enabled",
           f"{ALIAS} should point to an enabled customer managed key; it is {meta.get('KeyManager')} and {meta.get('KeyState')}.")
    expect(kms.get_key_rotation_status(KeyId=arn).get("KeyRotationEnabled"),
           "Automatic key rotation is off. Requirement 1 asks for rotation (enable_key_rotation = true).")
    print(f"{ALIAS} is a customer managed key with automatic rotation")


# --------------------------------------------------------------------------- 2. the bucket


def check_bucket():
    s3, kms = aws("s3"), aws("kms")
    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError:
        fail(f"There is no bucket named {BUCKET}. Requirement 2.")
    try:
        rule = s3.get_bucket_encryption(Bucket=BUCKET)["ServerSideEncryptionConfiguration"]["Rules"][0]
    except ClientError:
        fail(f"{BUCKET} has no default encryption configuration. Requirement 2: SSE-KMS with your key.")
    default = rule.get("ApplyServerSideEncryptionByDefault", {})
    expect(default.get("SSEAlgorithm") == "aws:kms",
           f"Default encryption is {default.get('SSEAlgorithm')}; requirement 2 asks for SSE-KMS (aws:kms) with your key.")
    configured = default.get("KMSMasterKeyID")
    expect(configured, "Default encryption uses aws:kms without a key, so S3 uses the AWS managed key aws/s3. Use your key.")
    try:
        configured_arn = kms.describe_key(KeyId=configured)["KeyMetadata"]["Arn"]
    except ClientError:
        fail(f"Default encryption names the key {configured}, which doesn't exist.")
    expect(configured_arn == key_arn(), f"Default encryption uses {configured}, not the {ALIAS} key.")
    expect(rule.get("BucketKeyEnabled") is True,
           "Turn on the S3 Bucket Key (bucket_key_enabled = true): without it, every object operation calls KMS.")
    try:
        block = s3.get_public_access_block(Bucket=BUCKET)["PublicAccessBlockConfiguration"]
    except ClientError:
        fail(f"{BUCKET} has no public access block. Requirement 2: turn on all four settings.")
    off = [name for name, value in block.items() if value is not True]
    expect(not off, f"These public access block settings are off: {', '.join(off)}.")
    status = s3.get_bucket_versioning(Bucket=BUCKET).get("Status")
    expect(status == "Enabled", f"Versioning is {status or 'not set'}; requirement 2 asks for it to be Enabled.")
    print(f"{BUCKET} encrypts with your key and a bucket key, blocks public access and keeps versions")


# --------------------------------------------------------------------------- 3. the bucket policy


def check_bucket_policy():
    s3 = aws("s3")
    try:
        document = s3.get_bucket_policy(Bucket=BUCKET)["Policy"]
    except ClientError as error:
        if error.response["Error"]["Code"] == "NoSuchBucket":
            fail(f"There is no bucket named {BUCKET}. Requirement 2, then 3.")
        fail(f"{BUCKET} has no bucket policy. Requirement 3.")
    policies = [json.dumps(ALLOW_ALL), as_identity_policy(document)]
    obj, bucket, kms_key = f"arn:aws:s3:::{BUCKET}/training/2026-11.csv", f"arn:aws:s3:::{BUCKET}", key_arn()
    model = f"arn:aws:s3:::{BUCKET}/models/fraud-xgb/model.tar.gz"
    cases = [
        ("s3:GetObject", obj, {"aws:SecureTransport": False}, "explicitDeny",
         "Requests without TLS must be denied for every S3 action (aws:SecureTransport is false)."),
        ("s3:ListBucket", bucket, {"aws:SecureTransport": False}, "explicitDeny",
         "The TLS deny must cover the bucket itself too, not only its objects: list both ARNs as resources."),
        ("s3:PutObject", model, {"aws:SecureTransport": True, "s3:x-amz-server-side-encryption": "AES256"}, "explicitDeny",
         "An upload that asks for SSE-S3 (x-amz-server-side-encryption: AES256) must be denied; only aws:kms is allowed."),
        ("s3:GetObject", obj, {"aws:SecureTransport": True}, "allowed",
         "The policy also blocks normal reads over TLS. Deny only insecure transport and the wrong encryption."),
        ("s3:PutObject", model, {"aws:SecureTransport": True, "s3:x-amz-server-side-encryption": "aws:kms",
                                 "s3:x-amz-server-side-encryption-aws-kms-key-id": kms_key}, "allowed",
         "The policy also blocks uploads over TLS that use SSE-KMS with your key."),
    ]
    for action, resource, context, want, message in cases:
        got = custom(policies, action, resource, context)
        expect(got == want, f"{message}\nSimulated {describe(action, resource, context)}: {got}, expected {want}.")
    print("The bucket policy refuses requests without TLS and uploads that ask for another encryption")


# --------------------------------------------------------------------------- 4. the training role


def check_training_role():
    try:
        role = iam.get_role(RoleName=TRAINING_ROLE)["Role"]
    except ClientError:
        fail(f"There is no role named {TRAINING_ROLE}. Requirement 4.")
    trust = role["AssumeRolePolicyDocument"]
    trust = json.loads(trust) if isinstance(trust, str) else trust
    principals = []
    for statement in trust.get("Statement", []):
        if statement.get("Effect") == "Allow":
            principals.append(statement.get("Principal"))
    services = set()
    for p in principals:
        if not isinstance(p, dict) or set(p) != {"Service"}:
            fail(f"The trust policy allows {p}; only the SageMaker AI service may assume {TRAINING_ROLE}.")
        services |= set([p["Service"]] if isinstance(p["Service"], str) else p["Service"])
    expect(services == {"sagemaker.amazonaws.com"},
           f"The role trusts {sorted(services) or 'nobody'}; it should trust only sagemaker.amazonaws.com.")

    base, acct = f"arn:aws:s3:::{BUCKET}", account()
    kms_key = key_arn()
    logs = f"arn:aws:logs:{region()}:{acct}:log-group:/aws/sagemaker/TrainingJobs:log-stream:fraud-xgb-1/algo-1"
    allowed = [
        ("s3:GetObject", f"{base}/training/2026-11.csv", None, "read the training data"),
        ("s3:ListBucket", base, {"s3:prefix": "training/"}, "list the training/ prefix"),
        ("s3:PutObject", f"{base}/models/fraud-xgb-1/model.tar.gz", None, "write the model under models/"),
        ("kms:Decrypt", kms_key, None, "decrypt with the key"),
        ("kms:GenerateDataKey", kms_key, None, "create data keys for the model it writes"),
        ("logs:PutLogEvents", logs, None, "write its logs to /aws/sagemaker/TrainingJobs"),
    ]
    for action, resource, context, purpose in allowed:
        got = principal(TRAINING_ROLE, action, resource, context)
        expect(got == "allowed", f"The training role can't {purpose}: {describe(action, resource, context)} is {got}.")
    denied = [
        ("s3:GetObject", f"{base}/raw/cardholders.csv", None, "read outside training/"),
        ("s3:ListBucket", base, {"s3:prefix": "raw/"}, "list outside training/ (use a condition on s3:prefix)"),
        ("s3:PutObject", f"{base}/training/2026-11.csv", None, "overwrite the training data"),
        ("s3:DeleteObject", f"{base}/models/fraud-xgb-1/model.tar.gz", None, "delete objects"),
        ("s3:GetObject", "arn:aws:s3:::payments-raw/training/2026-11.csv", None, "read another bucket"),
        ("s3:PutBucketPolicy", base, None, "change the bucket policy"),
        ("kms:Decrypt", f"arn:aws:kms:{region()}:{acct}:key/00000000-0000-0000-0000-000000000000", None, "use other keys"),
        ("kms:ScheduleKeyDeletion", kms_key, None, "delete the key"),
    ]
    for action, resource, context, purpose in denied:
        got = principal(TRAINING_ROLE, action, resource, context)
        expect(got != "allowed",
               f"The training role can {purpose}: {describe(action, resource, context)} is allowed. Requirement 4 "
               "asks for least privilege.")
    print(f"{TRAINING_ROLE} trusts only SageMaker AI and can do exactly what a training job needs")


# --------------------------------------------------------------------------- 5. the network


def private_vpc() -> tuple[str, list[str]]:
    ec2 = aws("ec2")
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [VPC_NAME]}])["Vpcs"]
    expect(vpcs, f"There is no VPC tagged Name = {VPC_NAME}. Requirement 5.")
    vpc = vpcs[0]["VpcId"]
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc]}])["Subnets"]
    return vpc, sorted(s["SubnetId"] for s in subnets)


def check_network():
    ec2 = aws("ec2")
    vpc, subnets = private_vpc()
    details = ec2.describe_subnets(SubnetIds=subnets)["Subnets"] if subnets else []
    zones = {s["AvailabilityZone"] for s in details}
    expect(len(subnets) >= 2 and len(zones) >= 2,
           f"{VPC_NAME} has {len(subnets)} subnet(s) in {len(zones)} Availability Zone(s); create two private subnets in two zones.")
    public = [s["SubnetId"] for s in details if s.get("MapPublicIpOnLaunch")]
    expect(not public, f"These subnets give instances public IP addresses: {public}.")
    gateways = ec2.describe_internet_gateways(Filters=[{"Name": "attachment.vpc-id", "Values": [vpc]}])["InternetGateways"]
    expect(not gateways, f"{VPC_NAME} has an internet gateway attached; private subnets reach AWS through endpoints only.")
    endpoints = ec2.describe_vpc_endpoints(Filters=[{"Name": "vpc-id", "Values": [vpc]}])["VpcEndpoints"]
    s3_endpoints = [e for e in endpoints if e["ServiceName"].endswith(".s3") and e.get("VpcEndpointType") == "Gateway"]
    expect(s3_endpoints, f"{VPC_NAME} has no S3 gateway endpoint (service com.amazonaws.<region>.s3, type Gateway).")
    endpoint = s3_endpoints[0]
    expect(endpoint.get("RouteTableIds"),
           "The S3 gateway endpoint isn't associated with any route table, so no subnet routes to it. Set route_table_ids.")
    policy = endpoint.get("PolicyDocument") or json.dumps(ALLOW_ALL)
    documents = [as_identity_policy(policy)]
    mine = custom(documents, "s3:GetObject", f"arn:aws:s3:::{BUCKET}/training/2026-11.csv")
    expect(mine == "allowed", f"The endpoint policy blocks reading {BUCKET}: s3:GetObject is {mine}.")
    other = custom(documents, "s3:GetObject", "arn:aws:s3:::someone-elses-bucket/data.csv")
    expect(other != "allowed",
           "Through the endpoint, code in the VPC can read any bucket, including buckets in other accounts, which "
           f"is a way to move data out. Limit the endpoint policy to {BUCKET} (requirement 5).")
    print(f"{VPC_NAME} has private subnets in two zones and an S3 endpoint that reaches only {BUCKET}")


# --------------------------------------------------------------------------- 6. the data scientist role


def check_data_scientist():
    try:
        iam.get_role(RoleName=SCIENTIST_ROLE)
    except ClientError:
        fail(f"There is no role named {SCIENTIST_ROLE}. Requirement 6.")
    _, subnets = private_vpc()
    expect(subnets, f"{VPC_NAME} has no subnets yet; requirement 5 comes first.")
    acct, kms_key = account(), key_arn()
    job = f"arn:aws:sagemaker:{region()}:{acct}:training-job/fraud-xgb-1"
    good = {"sagemaker:NetworkIsolation": True, "sagemaker:VpcSubnets": subnets, "sagemaker:VolumeKmsKey": kms_key}
    got = principal(SCIENTIST_ROLE, "sagemaker:CreateTrainingJob", job, good)
    expect(got == "allowed",
           f"A compliant training job is refused: {describe('sagemaker:CreateTrainingJob', job, good)} is {got}.")

    def without(key):
        return {k: v for k, v in good.items() if k != key}

    bad = [
        ({**good, "sagemaker:NetworkIsolation": False}, "a job without network isolation"),
        (without("sagemaker:NetworkIsolation"),
         "a job that doesn't set network isolation (a Deny on false misses requests that leave the key out; "
         "allow only when it is true)"),
        (without("sagemaker:VpcSubnets"), "a job outside any VPC (no sagemaker:VpcSubnets)"),
        ({**good, "sagemaker:VpcSubnets": [subnets[0], "subnet-0abc1234def567890"]},
         "a job in a subnet outside ml-private (compare every value with ForAllValues:StringEquals)"),
        (without("sagemaker:VolumeKmsKey"), "a job without a volume KMS key"),
        ({**good, "sagemaker:VolumeKmsKey": f"arn:aws:kms:{region()}:{acct}:key/00000000-0000-0000-0000-000000000000"},
         "a job encrypted with another key"),
    ]
    for context, what in bad:
        got = principal(SCIENTIST_ROLE, "sagemaker:CreateTrainingJob", job, context)
        expect(got != "allowed", f"The data scientist role can start {what}. Requirement 6.")

    training_role = f"arn:aws:iam::{acct}:role/{TRAINING_ROLE}"
    got = principal(SCIENTIST_ROLE, "iam:PassRole", training_role, {"iam:PassedToService": "sagemaker.amazonaws.com"})
    expect(got == "allowed", f"The data scientist role can't pass {TRAINING_ROLE} to SageMaker AI (iam:PassRole is {got}), "
                             "so it can't start any job.")
    for resource, service, what in [
        (training_role, "ec2.amazonaws.com", f"pass {TRAINING_ROLE} to EC2 (check iam:PassedToService)"),
        (f"arn:aws:iam::{acct}:role/OrganizationAccountAccessRole", "sagemaker.amazonaws.com",
         "pass any other role, for example an administrator role, to SageMaker AI"),
    ]:
        got = principal(SCIENTIST_ROLE, "iam:PassRole", resource, {"iam:PassedToService": service})
        expect(got != "allowed", f"The data scientist role can {what}. Requirement 6.")
    print(f"{SCIENTIST_ROLE} can only start isolated, encrypted jobs in private subnets with the training role")


checks = {"key": check_key, "bucket": check_bucket, "bucket-policy": check_bucket_policy,
          "training-role": check_training_role, "network": check_network, "data-scientist": check_data_scientist}
if step not in checks:
    fail(f"Unknown check {step!r}; use one of {', '.join(checks)}")
checks[step]()
