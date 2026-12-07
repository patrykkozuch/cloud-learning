"""Checks for the event-driven workflow lab.

Usage: check.py bus|rule|workflow|workflow-role|trigger|end-to-end
"""

import fnmatch
import json
import sys
import time
import uuid

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

BUS = "saa-orders"
RULE = "saa-order-placed"
MACHINE = "saa-fulfilment"
TABLE = "saa-fulfilment"
QUEUE = "saa-warehouse"
DLQ = "saa-events-dlq"

events = aws("events")
sfn = aws("stepfunctions")
iam = aws("iam")
ddb = aws("dynamodb")
sqs = aws("sqs")


def as_list(value):
    return value if isinstance(value, list) else [value]


def account_region():
    arn = ddb.describe_table(TableName=TABLE)["Table"]["TableArn"]
    parts = arn.split(":")
    return parts[4], parts[3]


def rule():
    try:
        return events.describe_rule(Name=RULE, EventBusName=BUS)
    except ClientError:
        fail(f"No rule named {RULE} on the {BUS} event bus. Run Apply and fix any errors it reports.")


def machine():
    for page in sfn.get_paginator("list_state_machines").paginate():
        for sm in page["stateMachines"]:
            if sm["name"] == MACHINE:
                return sfn.describe_state_machine(stateMachineArn=sm["stateMachineArn"])
    fail(f"No state machine named {MACHINE}. Run Apply and fix any errors it reports.")


def role_statements(role_arn):
    name = role_arn.split("/")[-1]
    statements = []
    try:
        for policy_name in iam.list_role_policies(RoleName=name)["PolicyNames"]:
            document = iam.get_role_policy(RoleName=name, PolicyName=policy_name)["PolicyDocument"]
            document = json.loads(document) if isinstance(document, str) else document
            statements += as_list(document.get("Statement", []))
        for attached in iam.list_attached_role_policies(RoleName=name)["AttachedPolicies"]:
            policy = iam.get_policy(PolicyArn=attached["PolicyArn"])["Policy"]
            version = iam.get_policy_version(PolicyArn=attached["PolicyArn"], VersionId=policy["DefaultVersionId"])
            document = version["PolicyVersion"]["Document"]
            document = json.loads(document) if isinstance(document, str) else document
            statements += as_list(document.get("Statement", []))
    except ClientError:
        fail(f"Cannot read the policies of role {name}. Run Apply and fix any errors it reports.")
    return statements


def allowed(statements, action, resource):
    def matches(patterns, value):
        return any(fnmatch.fnmatchcase(value.lower(), p.lower()) for p in as_list(patterns))

    decision = False
    for st in statements:
        if not matches(st.get("Action", []), action) or not matches(st.get("Resource", []), resource):
            continue
        if st.get("Effect") == "Deny":
            return False
        decision = True
    return decision


def states(definition):
    return definition.get("States", {})


def reaches_fail(all_states, start, seen=None):
    """Does following Next from start end in a Fail state, and which task resources are on the way?"""
    seen = seen or set()
    resources = []
    name = start
    while name and name not in seen:
        seen.add(name)
        state = all_states.get(name, {})
        if state.get("Type") == "Fail":
            return True, resources
        if state.get("Type") == "Task":
            resources.append(state.get("Resource", ""))
        name = state.get("Next")
    return False, resources


step = sys.argv[1]

if step == "bus":
    try:
        bus = events.describe_event_bus(Name=BUS)
    except ClientError:
        fail(f"No custom event bus named {BUS}. Add an aws_cloudwatch_event_bus.")
    print(f"Order events have their own bus: {bus['Arn']}")

elif step == "rule":
    r = rule()
    expect(r.get("EventPattern"), f"{RULE} has no event pattern.")
    expect(r.get("State", "ENABLED") == "ENABLED", f"{RULE} is disabled.")
    account, region = account_region()

    def event(source, detail_type):
        return json.dumps({
            "id": "1", "account": account, "source": source, "time": "2026-12-07T10:00:00Z", "region": region,
            "resources": [], "detail-type": detail_type, "detail": {"order_id": "o-1", "total": 10},
        })

    def match(source, detail_type):
        return events.test_event_pattern(EventPattern=r["EventPattern"], Event=event(source, detail_type))["Result"]

    expect(match("saa.orders", "OrderPlaced"), f"{RULE} does not match an OrderPlaced event from saa.orders.")
    expect(not match("saa.orders", "OrderCancelled"), f"{RULE} also matches OrderCancelled events; match "
           "detail-type OrderPlaced only.")
    expect(not match("saa.marketing", "OrderPlaced"), f"{RULE} matches OrderPlaced events from any source; "
           "add source = [\"saa.orders\"] to the pattern.")
    print(f"{RULE} matches OrderPlaced events from saa.orders and nothing else")

elif step == "workflow":
    sm = machine()
    expect(sm.get("type", "STANDARD") == "STANDARD", f"{MACHINE} is an EXPRESS workflow. Fulfilment runs once per "
           "order and must not repeat steps, so use a STANDARD workflow (exactly-once, with execution history).")
    definition = json.loads(sm["definition"])
    all_states = states(definition)
    tasks = {name: s for name, s in all_states.items() if s.get("Type") == "Task"}
    resources = {name: s.get("Resource", "") for name, s in tasks.items()}
    expect(not any("lambda" in r.lower() for r in resources.values()),
           "The workflow invokes Lambda. Use the DynamoDB and SQS service integrations directly.")
    put = [n for n, r in resources.items() if r.endswith(":dynamodb:putItem")]
    expect(put, "No state records the order with arn:aws:states:::dynamodb:putItem.")
    table = tasks[put[0]].get("Parameters", {}).get("TableName")
    expect(table == TABLE, f"The putItem step writes to {table}; it should write to {TABLE}.")
    send = [n for n, r in resources.items() if r.endswith(":sqs:sendMessage")]
    expect(send, "No state notifies the warehouse with arn:aws:states:::sqs:sendMessage.")
    notify = tasks[send[0]]
    retriers = notify.get("Retry", [])
    expect(any(int(r.get("MaxAttempts", 3)) >= 3 and float(r.get("BackoffRate", 2.0)) >= 2 for r in retriers),
           f"{send[0]} has no Retry with at least 3 attempts and exponential backoff (BackoffRate of 2 or more).")
    catchers = notify.get("Catch", [])
    expect(catchers, f"{send[0]} has no Catch: when its retries run out, the execution fails without recording why.")
    ends_in_fail, on_path = reaches_fail(all_states, catchers[0].get("Next"))
    expect(ends_in_fail, f"The Catch of {send[0]} does not lead to a Fail state.")
    expect(any(r.endswith(":dynamodb:updateItem") for r in on_path),
           f"The failure path after {send[0]} does not mark the order as FAILED with dynamodb:updateItem.")
    print(f"{MACHINE} records the order, notifies the warehouse with retries, and records failures")

elif step == "workflow-role":
    sm = machine()
    statements = role_statements(sm["roleArn"])
    account, region = account_region()
    table_arn = f"arn:aws:dynamodb:{region}:{account}:table/{TABLE}"
    queue_arn = f"arn:aws:sqs:{region}:{account}:{QUEUE}"
    for action, resource in (("dynamodb:PutItem", table_arn), ("dynamodb:UpdateItem", table_arn),
                             ("sqs:SendMessage", queue_arn)):
        expect(allowed(statements, action, resource), f"The workflow's role does not allow {action} on "
               f"{resource.split(':')[-1]}.")
    for action, resource in (("dynamodb:PutItem", f"arn:aws:dynamodb:{region}:{account}:table/payroll"),
                             ("dynamodb:DeleteTable", table_arn), ("dynamodb:Scan", table_arn),
                             ("sqs:SendMessage", f"arn:aws:sqs:{region}:{account}:another-queue"),
                             ("sqs:DeleteQueue", queue_arn)):
        expect(not allowed(statements, action, resource), f"The workflow's role allows {action} on "
               f"{resource.split(':')[-1]}. Grant only PutItem and UpdateItem on {TABLE} and SendMessage on {QUEUE}.")
    print("The workflow's role can only write to the fulfilment table and send to the warehouse queue")

elif step == "trigger":
    r = rule()
    sm = machine()
    targets = events.list_targets_by_rule(Rule=RULE, EventBusName=BUS)["Targets"]
    target = next((t for t in targets if t["Arn"] == sm["stateMachineArn"]), None)
    expect(target, f"{RULE} does not target the {MACHINE} state machine. Add an aws_cloudwatch_event_target.")
    expect(target.get("RoleArn"), "The target has no role, so EventBridge cannot start executions.")
    statements = role_statements(target["RoleArn"])
    expect(allowed(statements, "states:StartExecution", sm["stateMachineArn"]),
           "The EventBridge role does not allow states:StartExecution on the state machine.")
    other = sm["stateMachineArn"].rsplit(":", 1)[0] + ":payroll"
    expect(not allowed(statements, "states:StartExecution", other),
           "The EventBridge role may start any state machine. Limit it to this one.")
    dlq_arn = target.get("DeadLetterConfig", {}).get("Arn", "")
    expect(dlq_arn.split(":")[-1] == DLQ, f"The target has no dead-letter queue named {DLQ}: events that cannot be "
           "delivered would be dropped after the retries.")
    url = sqs.get_queue_url(QueueName=DLQ)["QueueUrl"]
    policy = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["Policy"])["Attributes"].get("Policy")
    expect(policy, f"{DLQ} has no queue policy, so EventBridge cannot send failed events to it.")
    text = json.dumps(json.loads(policy))
    expect("events.amazonaws.com" in text and r["Arn"] in text,
           f"The {DLQ} policy should allow events.amazonaws.com with aws:SourceArn set to the rule's ARN.")
    print(f"{RULE} starts {MACHINE} with a least-privilege role, and keeps undeliverable events in {DLQ}")

elif step == "end-to-end":
    sm = machine()
    order_id = f"o-check-{uuid.uuid4().hex[:8]}"
    result = events.put_events(Entries=[{
        "EventBusName": BUS, "Source": "saa.orders", "DetailType": "OrderPlaced",
        "Detail": json.dumps({"order_id": order_id, "total": 42}),
    }])
    expect(result.get("FailedEntryCount", 0) == 0, f"PutEvents failed: {result['Entries']}")
    queue_url = sqs.get_queue_url(QueueName=QUEUE)["QueueUrl"]
    status, picked = None, False
    deadline = time.time() + 15
    while time.time() < deadline and not (status and picked):
        item = ddb.get_item(TableName=TABLE, Key={"order_id": {"S": order_id}}).get("Item")
        status = item["status"]["S"] if item and "status" in item else status
        for message in sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=1,
                                           VisibilityTimeout=0).get("Messages", []):
            if order_id in message["Body"]:
                picked = True
                sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=message["ReceiptHandle"])
    ddb.delete_item(TableName=TABLE, Key={"order_id": {"S": order_id}})
    if not (status == "RECEIVED" and picked):
        executions = sfn.list_executions(stateMachineArn=sm["stateMachineArn"], maxResults=5)["executions"]
        failed = [e for e in executions if e["status"] == "FAILED"]
        detail = ""
        if failed:
            described = sfn.describe_execution(executionArn=failed[0]["executionArn"])
            detail = f" The latest failed execution says: {described.get('error')} {described.get('cause', '')}"
        expect(status == "RECEIVED", f"The test order was not recorded in {TABLE} (status {status}).{detail}")
        fail(f"The test order was recorded, but no message reached {QUEUE}.{detail}")
    print(f"A test OrderPlaced event was recorded in {TABLE} and reached the warehouse queue")

else:
    fail(f"Unknown step {step}")
