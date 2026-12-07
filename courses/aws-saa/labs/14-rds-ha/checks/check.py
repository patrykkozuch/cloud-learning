"""Checks for the highly available database lab.

Usage: check.py network|credentials|multi-az|encryption|backups|storage|replica
"""

import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

PRIMARY = "saa-orders-db"
REPLICA = "saa-orders-replica"

rds = aws("rds")
ec2 = aws("ec2")


def instance(identifier, what="the order database"):
    try:
        return rds.describe_db_instances(DBInstanceIdentifier=identifier)["DBInstances"][0]
    except ClientError as error:
        if error.response["Error"]["Code"] in ("DBInstanceNotFound", "DBInstanceNotFoundFault"):
            fail(f"No DB instance named {identifier} ({what}). Run Apply and fix any errors it reports.")
        raise


def group_named(name):
    groups = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [name]}])["SecurityGroups"]
    expect(groups, f"Security group {name} does not exist. Run Apply and fix any errors it reports.")
    return groups[0]


def attached_groups(db):
    return {g["VpcSecurityGroupId"] for g in db.get("VpcSecurityGroups", [])}


step = sys.argv[1]

if step == "network":
    db = instance(PRIMARY)
    expect(not db.get("PubliclyAccessible"),
           f"{PRIMARY} is publicly accessible, so it gets a public IP address. Set publicly_accessible = false: "
           "only the application servers should reach the database.")
    db_group, app_group = group_named("saa-orders-db"), group_named("saa-orders-app")
    expect(db_group["GroupId"] in attached_groups(db), f"{PRIMARY} does not use the saa-orders-db security group.")
    from_app = False
    for rule in db_group.get("IpPermissions", []):
        ranges = [r["CidrIp"] for r in rule.get("IpRanges", [])] + [r["CidrIpv6"] for r in rule.get("Ipv6Ranges", [])]
        expect(not ranges, f"saa-orders-db still allows traffic from {', '.join(ranges)}. Replace cidr_ipv4 with "
               "referenced_security_group_id = aws_security_group.app.id.")
        ports = (rule.get("IpProtocol"), rule.get("FromPort"), rule.get("ToPort"))
        for pair in rule.get("UserIdGroupPairs", []):
            if pair.get("GroupId") == app_group["GroupId"] and ports == ("tcp", 5432, 5432):
                from_app = True
            else:
                fail(f"saa-orders-db has an extra rule for {ports} from {pair.get('GroupId')}. Allow only TCP 5432 "
                     "from saa-orders-app.")
    expect(from_app, "saa-orders-db does not allow TCP 5432 from the saa-orders-app security group.")
    print(f"{PRIMARY} is private and accepts PostgreSQL only from the application servers")

elif step == "credentials":
    db = instance(PRIMARY)
    secret = db.get("MasterUserSecret")
    expect(secret, "The master password comes from the configuration: it sits in plain text in the code and the "
           "Terraform state, and never rotates. Remove password (and the db_password variable) and set "
           "manage_master_user_password = true.")
    print(f"RDS keeps the master password in Secrets Manager ({secret['SecretArn'].split(':')[-1]})")

elif step == "multi-az":
    db = instance(PRIMARY)
    expect(db.get("MultiAZ"), f"{PRIMARY} runs in a single AZ: if that AZ fails, the orders stop. Set "
           "multi_az = true for a synchronous standby in another AZ.")
    print(f"{PRIMARY} has a standby in another AZ with automatic failover")

elif step == "encryption":
    db = instance(PRIMARY)
    expect(db.get("StorageEncrypted"), f"{PRIMARY} is not encrypted at rest. Set storage_encrypted = true "
           "(encryption is chosen at creation, so Terraform replaces the instance).")
    print(f"{PRIMARY} storage, backups and snapshots are encrypted")

elif step == "backups":
    db = instance(PRIMARY)
    days = db.get("BackupRetentionPeriod", 0)
    expect(days > 0, f"Automated backups are off on {PRIMARY} (retention 0 days): there is no point-in-time "
           "recovery. Set backup_retention_period = 7.")
    expect(days >= 7, f"{PRIMARY} keeps backups for {days} day(s); the requirement is at least 7.")
    print(f"{PRIMARY} keeps automated backups for {days} days, with point-in-time recovery")

elif step == "storage":
    db = instance(PRIMARY)
    allocated, ceiling = db.get("AllocatedStorage", 0), db.get("MaxAllocatedStorage")
    expect(ceiling and ceiling > allocated, f"Storage autoscaling is off on {PRIMARY}: when its {allocated} GiB "
           "fill up, writes fail. Set max_allocated_storage = 100.")
    expect(ceiling >= 100, f"Storage can grow only to {ceiling} GiB; allow at least 100 GiB.")
    print(f"{PRIMARY} storage grows automatically from {allocated} GiB up to {ceiling} GiB")

elif step == "replica":
    instance(PRIMARY)
    replica = instance(REPLICA, "the reporting replica")
    source = (replica.get("ReadReplicaSourceDBInstanceIdentifier") or "").split(":")[-1]
    expect(source == PRIMARY, f"{REPLICA} is not a read replica of {PRIMARY}. Set "
           "replicate_source_db = aws_db_instance.orders.identifier.")
    expect(not replica.get("PubliclyAccessible"), f"{REPLICA} is publicly accessible. Set publicly_accessible = false.")
    db_group = group_named("saa-orders-db")
    expect(db_group["GroupId"] in attached_groups(replica),
           f"{REPLICA} does not use the saa-orders-db security group, so the application servers cannot reach it. "
           "Set vpc_security_group_ids on the replica too.")
    print(f"{REPLICA} replicates {PRIMARY} asynchronously for reporting queries")

else:
    fail(f"Unknown step {step}")
