"""Checks for the shared file storage lab.

Usage: check.py encryption|mount-targets|nfs|lifecycle|throughput|access-point|policy
"""

import fnmatch
import json
import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

NAME = "saa-uploads"

efs = aws("efs")
ec2 = aws("ec2")


def as_list(value):
    return value if isinstance(value, list) else [value]


def file_system():
    for fs in efs.describe_file_systems()["FileSystems"]:
        if fs.get("Name") == NAME or fs.get("CreationToken") == NAME:
            return fs
    fail(f"No EFS file system named {NAME}. Run Apply and fix any errors it reports.")


def group_named(name):
    groups = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [name]}])["SecurityGroups"]
    expect(groups, f"Security group {name} does not exist.")
    return groups[0]


def access_point(fs_id):
    points = efs.describe_access_points(FileSystemId=fs_id)["AccessPoints"]
    expect(points, "The file system has no access point.")
    return points[0]


def condition_holds(condition, context):
    for operator, tests in condition.items():
        for key, values in tests.items():
            present, value = key in context, str(context.get(key, "")).lower()
            wanted = [str(v).lower() for v in as_list(values)]
            if operator in ("Bool", "StringEquals", "ArnEquals", "ArnLike", "StringLike"):
                ok = present and any(fnmatch.fnmatchcase(value, w) for w in wanted)
            elif operator in ("StringNotEquals", "ArnNotEquals", "ArnNotLike", "StringNotLike"):
                ok = not present or not any(fnmatch.fnmatchcase(value, w) for w in wanted)
            else:
                fail(f"The check does not understand the condition operator {operator}.")
            if not ok:
                return False
    return True


def decision(statements, action, context):
    applying = []
    for statement in statements:
        actions = as_list(statement.get("Action", []))
        if not any(fnmatch.fnmatchcase(action.lower(), a.lower()) for a in actions):
            continue
        if condition_holds(statement.get("Condition", {}), context):
            applying.append(statement)
    if any(s.get("Effect") == "Deny" for s in applying):
        return "deny"
    if any(s.get("Effect") == "Allow" for s in applying):
        return "allow"
    return "implicit deny"


step = sys.argv[1]

if step == "encryption":
    fs = file_system()
    expect(fs.get("Encrypted"), f"{NAME} is not encrypted at rest. Set encrypted = true (encryption can only be "
           "chosen when the file system is created, so Terraform replaces it).")
    print(f"{NAME} is encrypted at rest")

elif step == "mount-targets":
    fs = file_system()
    targets = efs.describe_mount_targets(FileSystemId=fs["FileSystemId"])["MountTargets"]
    expect(targets, "The file system has no mount targets.")
    subnet_ids = [t["SubnetId"] for t in targets]
    zones = {s["AvailabilityZone"] for s in ec2.describe_subnets(SubnetIds=subnet_ids)["Subnets"]}
    expect(len(zones) >= 2, f"Mount targets exist in {len(zones)} AZ. Add one in each AZ, so that servers mount "
           "locally and keep working if the other AZ fails.")
    efs_sg = group_named("saa-files-efs")["GroupId"]
    for target in targets:
        groups = efs.describe_mount_target_security_groups(MountTargetId=target["MountTargetId"])["SecurityGroups"]
        expect(efs_sg in groups, f"Mount target {target['MountTargetId']} does not use the saa-files-efs security group.")
    print("A mount target in each AZ, protected by saa-files-efs")

elif step == "nfs":
    rules = group_named("saa-files-efs")["IpPermissions"]
    app_sg = group_named("saa-files-app")["GroupId"]
    expect(rules, "saa-files-efs has no inbound rules, so nobody can mount.")
    for perm in rules:
        ports = (perm.get("IpProtocol"), perm.get("FromPort"), perm.get("ToPort"))
        expect(ports == ("tcp", 2049, 2049), f"saa-files-efs allows {ports}; NFS needs only TCP 2049.")
        expect(not perm.get("IpRanges") and not perm.get("Ipv6Ranges"),
               "saa-files-efs allows NFS from a CIDR block. Allow it only from the saa-files-app security group.")
        sources = {pair["GroupId"] for pair in perm.get("UserIdGroupPairs", [])}
        expect(sources == {app_sg}, "NFS should be allowed from the saa-files-app security group only.")
    print("Only the app servers' security group can reach NFS (TCP 2049)")

elif step == "lifecycle":
    fs = file_system()
    policies = efs.describe_lifecycle_configuration(FileSystemId=fs["FileSystemId"])["LifecyclePolicies"]
    merged = {k: v for policy in policies for k, v in policy.items()}
    for key, wanted, label in (("TransitionToIA", "AFTER_30_DAYS", "to Infrequent Access after 30 days"),
                               ("TransitionToArchive", "AFTER_90_DAYS", "to Archive after 90 days"),
                               ("TransitionToPrimaryStorageClass", "AFTER_1_ACCESS", "back to Standard on first access")):
        expect(merged.get(key) == wanted, f"Files do not move {label} ({key} is {merged.get(key, 'not set')}).")
    print("Files tier down to IA after 30 days and Archive after 90, and come back on access")

elif step == "throughput":
    fs = file_system()
    mode = fs.get("ThroughputMode")
    expect(mode == "elastic", f"The throughput mode is {mode}. Elastic throughput scales with spiky workloads "
           "and bills for what you use.")
    print("Elastic throughput")

elif step == "access-point":
    point = access_point(file_system()["FileSystemId"])
    user = point.get("PosixUser", {})
    expect((user.get("Uid"), user.get("Gid")) == (1001, 1001),
           f"The access point maps clients to {user.get('Uid')}:{user.get('Gid')}; expected 1001:1001.")
    root = point.get("RootDirectory", {})
    expect(root.get("Path") == "/uploads", f"The access point's root is {root.get('Path', '/')}; expected /uploads.")
    info = root.get("CreationInfo", {})
    expect((info.get("OwnerUid"), info.get("OwnerGid"), info.get("Permissions")) == (1001, 1001, "750"),
           "The access point should create /uploads owned by 1001:1001 with permissions 750.")
    print("The application enters at /uploads as 1001:1001")

elif step == "policy":
    fs = file_system()
    try:
        policy = json.loads(efs.describe_file_system_policy(FileSystemId=fs["FileSystemId"])["Policy"])
    except ClientError:
        fail("The file system has no file system policy.")
    statements = as_list(policy.get("Statement", []))
    ap_arn = access_point(fs["FileSystemId"])["AccessPointArn"]
    tls_via_ap = {"aws:SecureTransport": "true", "elasticfilesystem:AccessPointArn": ap_arn,
                  "elasticfilesystem:AccessedViaMountTarget": "true"}
    plain_via_ap = dict(tls_via_ap, **{"aws:SecureTransport": "false"})
    tls_direct = {"aws:SecureTransport": "true", "elasticfilesystem:AccessedViaMountTarget": "true"}
    for action in ("elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"):
        expect(decision(statements, action, tls_via_ap) == "allow",
               f"{action} over TLS through the access point is not allowed, so the application cannot work.")
        expect(decision(statements, action, plain_via_ap) == "deny",
               f"{action} without TLS is not explicitly denied. Deny every action when aws:SecureTransport is false.")
        expect(decision(statements, action, tls_direct) != "allow",
               f"{action} is allowed without the access point. Limit the Allow with elasticfilesystem:AccessPointArn.")
    expect(decision(statements, "elasticfilesystem:ClientRootAccess", tls_via_ap) != "allow",
           "Clients get root access. Grant only ClientMount and ClientWrite.")
    print("TLS is required, and clients mount and write only through the access point, without root access")

else:
    fail(f"Unknown step {step}")
