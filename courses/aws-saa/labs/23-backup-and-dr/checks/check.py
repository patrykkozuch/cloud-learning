"""Checks for the backup and disaster recovery lab.

Usage: check.py vault|dr-vault|plan|selection|lock|pitr|end-to-end
"""

import json
import sys
import time
from urllib.parse import unquote

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail, terraform_resources

VAULT = "saa-orders-vault"
DR_VAULT = "saa-orders-dr"
DR_REGION = "us-west-2"
PLAN = "saa-orders-daily"
SELECTION = "saa-orders-tagged"
ORDERS = "saa-orders"
SESSIONS = "saa-sessions"
RETENTION = 35
BACKUP_POLICY = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"

backup = aws("backup")
backup_dr = aws("backup", region_name=DR_REGION)
ddb = aws("dynamodb")
iam = aws("iam")


def vault(client, name, region):
    try:
        return client.describe_backup_vault(BackupVaultName=name)
    except ClientError:
        fail(f"No backup vault named {name} in {region}. Run Apply and fix any errors it reports.")


def customer_key(arn, region, vault_name):
    expect(arn, f"{vault_name} has no encryption key of its own. Set kms_key_arn to a customer managed key.")
    expect(arn.split(":")[3] == region, f"{vault_name} uses a key from {arn.split(':')[3]}. A vault in {region} "
           f"needs a key in {region}.")
    try:
        key = aws("kms", region_name=region).describe_key(KeyId=arn)["KeyMetadata"]
    except ClientError:
        fail(f"The key of {vault_name} does not exist. Run Apply and fix any errors it reports.")
    expect(key.get("KeyManager") == "CUSTOMER", f"{vault_name} uses an AWS managed key. Use a customer managed key, "
           "whose key policy you control — for example to let a recovery account use the backups.")
    return key


def plan():
    for page in backup.get_paginator("list_backup_plans").paginate():
        for item in page["BackupPlansList"]:
            if item["BackupPlanName"] == PLAN:
                return item["BackupPlanId"], backup.get_backup_plan(BackupPlanId=item["BackupPlanId"])["BackupPlan"]
    fail(f"No backup plan named {PLAN}. Run Apply and fix any errors it reports.")


def daily_at_five(expression):
    expression = " ".join((expression or "").split())
    if not (expression.startswith("cron(") and expression.endswith(")")):
        return False
    fields = expression[5:-1].split()
    if len(fields) != 6:
        return False
    minute, hour, day, month, weekday, year = fields
    return minute in ("0", "00") and hour in ("5", "05") and month == "*" and year == "*" and {day, weekday} == {
        "*", "?"}


def selection():
    plan_id, _ = plan()
    for page in backup.get_paginator("list_backup_selections").paginate(BackupPlanId=plan_id):
        for item in page["BackupSelectionsList"]:
            if item["SelectionName"] == SELECTION:
                return backup.get_backup_selection(BackupPlanId=plan_id, SelectionId=item["SelectionId"])[
                    "BackupSelection"]
    fail(f"No backup selection named {SELECTION} in {PLAN}. Run Apply and fix any errors it reports.")


def table(name):
    try:
        return ddb.describe_table(TableName=name)["Table"]
    except ClientError:
        fail(f"No DynamoDB table named {name}. Run Apply and fix any errors it reports.")


def table_tags(name):
    return {t["Key"]: t["Value"] for t in ddb.list_tags_of_resource(ResourceArn=table(name)["TableArn"]).get("Tags", [])}


def tag_conditions(sel):
    """(key, value, type) tag conditions of the selection."""
    conditions = [(c.get("ConditionKey"), c.get("ConditionValue"), c.get("ConditionType"))
                  for c in sel.get("ListOfTags", []) or []]
    for item in (sel.get("Conditions") or {}).get("StringEquals", []):
        conditions.append((item.get("ConditionKey", "").removeprefix("aws:ResourceTag/"), item.get("ConditionValue"),
                           "STRINGEQUALS"))
    if conditions:
        return conditions
    # The emulator doesn't return a selection's tag conditions, so read them from the Terraform state.
    for resource in terraform_resources("aws_backup_selection"):
        values = resource.get("values", {})
        if values.get("name") != SELECTION:
            continue
        for tag in values.get("selection_tag") or []:
            conditions.append((tag.get("key"), tag.get("value"), tag.get("type")))
        for condition in values.get("condition") or []:
            for item in condition.get("string_equals") or []:
                conditions.append((item.get("key", "").removeprefix("aws:ResourceTag/"), item.get("value"),
                                   "STRINGEQUALS"))
    return conditions


def selected_by_tags(conditions, tags):
    return any(kind == "STRINGEQUALS" and tags.get(key) == value for key, value, kind in conditions)


def document(raw):
    return json.loads(unquote(raw)) if isinstance(raw, str) else raw


step = sys.argv[1]

if step == "vault":
    v = vault(backup, VAULT, "us-east-1")
    customer_key(v.get("EncryptionKeyArn", ""), "us-east-1", VAULT)
    print(f"{VAULT} encrypts recovery points with a customer managed key")

elif step == "dr-vault":
    v = vault(backup_dr, DR_VAULT, DR_REGION)
    customer_key(v.get("EncryptionKeyArn", ""), DR_REGION, DR_VAULT)
    print(f"{DR_VAULT} in {DR_REGION} encrypts copies with its own customer managed key")

elif step == "plan":
    _, p = plan()
    rules = p.get("Rules", [])
    expect(rules, f"{PLAN} has no rules.")
    rule = next((r for r in rules if r.get("TargetBackupVaultName") == VAULT), None)
    expect(rule, f"No rule of {PLAN} stores recovery points in {VAULT}.")
    expression = rule.get("ScheduleExpression", "")
    expect(daily_at_five(expression), f"The rule runs on {expression or 'no schedule'}. Back up every day at 05:00 "
           "UTC: cron(0 5 * * ? *).")
    keep = rule.get("Lifecycle", {}).get("DeleteAfterDays")
    expect(keep == RETENTION, f"Recovery points are kept for {keep or 'ever'} days; keep them {RETENTION} days.")
    copies = rule.get("CopyActions", [])
    dr_arn = vault(backup_dr, DR_VAULT, DR_REGION)["BackupVaultArn"]
    copy = next((c for c in copies if c.get("DestinationBackupVaultArn") == dr_arn), None)
    expect(copy, f"The rule doesn't copy recovery points to {DR_VAULT} in {DR_REGION}, so a Regional outage "
           "would take the backups down with the data. Add a copy_action.")
    copy_keep = copy.get("Lifecycle", {}).get("DeleteAfterDays")
    expect(copy_keep == RETENTION, f"Copies in {DR_VAULT} are kept for {copy_keep or 'ever'} days; keep them "
           f"{RETENTION} days, like the originals.")
    print(f"{PLAN} backs up every day at 05:00 UTC, keeps {RETENTION} days, and copies each backup to {DR_REGION}")

elif step == "selection":
    sel = selection()
    listed = [arn for arn in sel.get("Resources") or [] if arn != "*"]
    expect(not listed, f"{SELECTION} lists resources by ARN. Select by tag instead, so new resources tagged "
           "backup = daily are protected without editing the plan.")
    conditions = tag_conditions(sel)
    expect(selected_by_tags(conditions, {"backup": "daily"}), f"{SELECTION} doesn't select resources tagged "
           "backup = daily. Add a selection_tag block.")
    role_name = sel.get("IamRoleArn", "").split("/")[-1]
    try:
        attached = [a["PolicyArn"] for a in iam.list_attached_role_policies(RoleName=role_name)["AttachedPolicies"]]
        trust = document(iam.get_role(RoleName=role_name)["Role"]["AssumeRolePolicyDocument"])
    except ClientError:
        fail(f"The selection's role {role_name or '(none)'} doesn't exist.")
    principals = [s.get("Principal", {}).get("Service") for s in trust.get("Statement", [])]
    expect("backup.amazonaws.com" in str(principals), f"{role_name} doesn't trust backup.amazonaws.com.")
    expect(BACKUP_POLICY in attached, f"{role_name} lacks AWSBackupServiceRolePolicyForBackup, so backups would fail.")
    expect(table_tags(ORDERS).get("backup") == "daily", f"The {ORDERS} table isn't tagged backup = daily, so the "
           "plan doesn't protect it.")
    expect(table_tags(SESSIONS).get("backup") != "daily", f"The {SESSIONS} table is tagged for backups; its data "
           "expires within an hour, so backing it up only costs money.")
    print(f"{SELECTION} protects every resource tagged backup = daily: {ORDERS} is in, {SESSIONS} is out")

elif step == "lock":
    v = vault(backup, VAULT, "us-east-1")
    expect(v.get("Locked"), f"{VAULT} has no vault lock, so anyone with backup:DeleteRecoveryPoint permission — or "
           "ransomware using stolen credentials — can delete the backups. Add an aws_backup_vault_lock_configuration.")
    low, high = v.get("MinRetentionDays"), v.get("MaxRetentionDays")
    expect(low is not None and low >= 7, f"The lock's minimum retention is {low} days; it must be at least 7.")
    expect(high is not None and RETENTION <= high <= 365, f"The lock's maximum retention is {high} days; it must "
           f"allow the {RETENTION}-day retention and be at most 365 days.")
    print(f"{VAULT} is locked: recovery points live at least {low} and at most {high} days")

elif step == "pitr":
    status = ddb.describe_continuous_backups(TableName=table(ORDERS)["TableName"])["ContinuousBackupsDescription"]
    pitr = status.get("PointInTimeRecoveryDescription", {}).get("PointInTimeRecoveryStatus")
    expect(pitr == "ENABLED", f"Point-in-time recovery is {pitr or 'off'} for {ORDERS}. Turn it on to restore the "
           "table to any second of the last 35 days.")
    print(f"{ORDERS} can be restored to any second of the last 35 days")

elif step == "end-to-end":
    sel = selection()
    orders_arn = table(ORDERS)["TableArn"]
    try:
        job = backup.start_backup_job(BackupVaultName=VAULT, ResourceArn=orders_arn, IamRoleArn=sel["IamRoleArn"],
                                      Lifecycle={"DeleteAfterDays": RETENTION})
    except ClientError as error:
        fail(f"An on-demand backup of {ORDERS} failed: {error.response['Error'].get('Message', error)}")
    point = ""
    for _ in range(30):
        state = backup.describe_backup_job(BackupJobId=job["BackupJobId"])
        if state.get("State") == "COMPLETED":
            point = state.get("RecoveryPointArn", "")
            break
        expect(state.get("State") not in ("FAILED", "ABORTED", "EXPIRED"),
               f"The backup job ended in state {state.get('State')}: {state.get('StatusMessage', '')}")
        time.sleep(1)
    expect(point, "The backup job didn't finish within 30 seconds.")
    try:
        backup.delete_recovery_point(BackupVaultName=VAULT, RecoveryPointArn=point)
    except ClientError:
        print(f"Backed up {ORDERS}, then tried to delete the new recovery point: the vault lock refused")
    else:
        fail("The check backed up the orders table and could delete the new recovery point right away. Lock the "
             "vault so recovery points can't be deleted before their minimum retention.")

else:
    fail(f"Unknown step {step}")
