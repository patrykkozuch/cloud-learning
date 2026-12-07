"""Checks for the CloudFormation quality gate lab.

Usage: check.py templates|exports|role|gate|errors|events
"""

import json
import sys
import time
import uuid

from cloudlearn.checks import aws, expect, fail, read_file

SHARED_STACK = "ml-shared"
GATE_STACK = "churn-quality-gate"
STATE_MACHINE = "churn-quality-gate"
QUEUE = "model-deployment-requests"
RULE = "churn-model-evaluated"

step = sys.argv[1]
cfn = aws("cloudformation")
sfn = aws("stepfunctions")


def stack_status(name: str) -> str | None:
    try:
        return cfn.describe_stacks(StackName=name)["Stacks"][0]["StackStatus"]
    except cfn.exceptions.ClientError:
        return None


def require_gate_stack() -> None:
    status = stack_status(GATE_STACK)
    if status in ("CREATE_COMPLETE", "UPDATE_COMPLETE"):
        return
    if status is None:
        fail(f"Stack {GATE_STACK} not found. Click **Deploy quality gate** (after the shared stack).")
    reasons = [e.get("ResourceStatusReason", "") for e in
               cfn.describe_stack_events(StackName=GATE_STACK)["StackEvents"]
               if "FAILED" in e.get("ResourceStatus", "")]
    reason = reasons[0].rstrip(".") + ". " if reasons else ""
    fail(f"Stack {GATE_STACK} is {status}. {reason}Fix the template, then deploy again (the deploy "
         "button deletes a stack in ROLLBACK_COMPLETE and creates it again).")


def state_machine_arn() -> str:
    require_gate_stack()
    for machine in sfn.list_state_machines()["stateMachines"]:
        if machine["name"] == STATE_MACHINE:
            return machine["stateMachineArn"]
    fail(f"State machine {STATE_MACHINE} not found")


def definition() -> dict:
    return json.loads(sfn.describe_state_machine(stateMachineArn=state_machine_arn())["definition"])


def queue_url() -> str:
    return aws("sqs").get_queue_url(QueueName=QUEUE)["QueueUrl"]


def wait_for(execution_arn: str) -> dict:
    for _ in range(40):
        result = sfn.describe_execution(executionArn=execution_arn)
        if result["status"] != "RUNNING":
            return result
        time.sleep(0.5)
    fail("The execution was still running after 20 seconds")


def drain_messages() -> list[str]:
    sqs, url, bodies = aws("sqs"), queue_url(), []
    for _ in range(10):
        messages = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", [])
        if not messages:
            break
        for message in messages:
            bodies.append(message["Body"])
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
    return bodies


def check_templates():
    for name in ("shared.yaml", "quality-gate.yaml"):
        body = read_file(name)
        try:
            cfn.validate_template(TemplateBody=body)
        except cfn.exceptions.ClientError as error:
            fail(f"{name} is not a valid template: {error.response['Error']['Message']}")
    print("Both templates are valid CloudFormation")


def check_exports():
    status = stack_status(SHARED_STACK)
    expect(status in ("CREATE_COMPLETE", "UPDATE_COMPLETE"),
           f"Stack {SHARED_STACK} is {status or 'not deployed'}. Click **Deploy shared stack**.")
    exports = {e["Name"]: e["Value"] for e in cfn.list_exports().get("Exports", [])}
    url = queue_url()
    arn = aws("sqs").get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    expect(exports.get("ml-shared-DeploymentQueueUrl") == url,
           "The shared stack doesn't export ml-shared-DeploymentQueueUrl (TODO 1). Deploy it again "
           "after adding the Export blocks.")
    expect(exports.get("ml-shared-DeploymentQueueArn") == arn,
           "The shared stack doesn't export ml-shared-DeploymentQueueArn (TODO 1)")
    print("The shared stack exports the deployment queue's URL and ARN")


def check_role():
    require_gate_stack()
    iam = aws("iam")
    names = iam.list_role_policies(RoleName="churn-quality-gate-sfn")["PolicyNames"]
    statements = []
    for name in names:
        document = iam.get_role_policy(RoleName="churn-quality-gate-sfn", PolicyName=name)["PolicyDocument"]
        if isinstance(document, str):
            document = json.loads(document)
        found = document.get("Statement", [])
        statements += found if isinstance(found, list) else [found]
    url = queue_url()
    arn = aws("sqs").get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    for statement in statements:
        actions = statement.get("Action")
        actions = actions if isinstance(actions, list) else [actions]
        resources = statement.get("Resource")
        resources = resources if isinstance(resources, list) else [resources]
        expect(actions == ["sqs:SendMessage"],
               f"The state machine role allows {actions}; it only needs sqs:SendMessage (TODO 2)")
        expect(resources == [arn],
               f"The state machine role applies to {resources}; limit it to the deployment queue's "
               "ARN, imported from the shared stack (TODO 2)")
    expect(statements, "The state machine role has no permissions")
    print("The state machine may only send messages to the deployment queue")


def run_gate(metrics: dict) -> tuple[dict, str]:
    marker = uuid.uuid4().hex
    payload = {"model_package_group": "churn", "model_version": f"check-{marker[:6]}", "metrics": metrics,
               "check": marker}
    started = sfn.start_execution(stateMachineArn=state_machine_arn(), input=json.dumps(payload))
    return wait_for(started["executionArn"]), marker


def check_gate():
    drain_messages()
    result, marker = run_gate({"auc": 0.91, "recall": 0.83})
    expect(result["status"] == "SUCCEEDED",
           f"A model with AUC 0.91 and recall 0.83 should pass the gate; the execution "
           f"{result['status']} ({result.get('error')}: {result.get('cause')})")
    bodies = drain_messages()
    expect(any(marker in body for body in bodies),
           "The passing model's evaluation didn't reach the deployment queue")
    for metrics, problem in (({"auc": 0.93, "recall": 0.71}, "recall 0.71"),
                             ({"auc": 0.80, "recall": 0.90}, "AUC 0.80")):
        result, marker = run_gate(metrics)
        expect(result["status"] == "FAILED" and result.get("error") == "QualityGateFailed",
               f"A model with {problem} must fail with QualityGateFailed; the execution "
               f"{result['status']} (TODO 3)")
        expect(not any(marker in body for body in drain_messages()),
               f"The model with {problem} reached the deployment queue")
    print("The gate queues models with AUC >= 0.85 and recall >= 0.80, and fails the others with "
          "QualityGateFailed")


def check_errors():
    states = definition()["States"]
    task = states.get("RequestDeployment", {})
    retries = task.get("Retry", [])
    expect(retries, "RequestDeployment has no Retry (TODO 4)")
    retry = retries[0]
    expect(retry.get("MaxAttempts", 3) >= 2 and retry.get("BackoffRate", 2.0) > 1,
           "Retry at least twice with a BackoffRate above 1, so the waits grow (TODO 4)")
    catches = task.get("Catch", [])
    expect(catches and "States.ALL" in catches[0].get("ErrorEquals", []),
           "Add a Catch for States.ALL to RequestDeployment (TODO 4)")
    target = states.get(catches[0].get("Next"), {})
    expect(target.get("Type") == "Fail" and target.get("Error") == "DeploymentRequestFailed",
           f"The Catch should go to a Fail state with the error DeploymentRequestFailed; it goes to "
           f"{catches[0].get('Next')!r} (TODO 4)")
    print("RequestDeployment retries with backoff and ends in DeploymentRequestFailed if it still fails")


def check_events():
    arn = state_machine_arn()
    events = aws("events")
    rule = events.describe_rule(Name=RULE)
    pattern = json.loads(rule["EventPattern"])
    expect(pattern.get("detail", {}).get("model_package_group") == ["churn"],
           "The rule should only match evaluations whose detail.model_package_group is churn (TODO 5a)")
    targets = events.list_targets_by_rule(Rule=RULE)["Targets"]
    expect(targets and targets[0].get("InputPath") == "$.detail",
           "The rule's target should pass only the event's detail: InputPath $.detail (TODO 5b)")

    before = {e["executionArn"] for e in sfn.list_executions(stateMachineArn=arn)["executions"]}
    drain_messages()
    marker = uuid.uuid4().hex
    for group in ("fraud", "churn"):
        detail = {"model_package_group": group, "model_version": f"event-{marker[:6]}",
                  "metrics": {"auc": 0.95, "recall": 0.9}, "check": f"{group}-{marker}"}
        events.put_events(Entries=[{"Source": "ml.training", "DetailType": "Model evaluated",
                                    "Detail": json.dumps(detail)}])
    new = []
    for _ in range(30):
        new = [e for e in sfn.list_executions(stateMachineArn=arn)["executions"] if e["executionArn"] not in before]
        if new and all(e["status"] != "RUNNING" for e in new):
            break
        time.sleep(0.5)
    inputs = [sfn.describe_execution(executionArn=e["executionArn"]) for e in new]
    expect(not any(f"fraud-{marker}" in r.get("input", "") for r in inputs),
           "The fraud team's evaluation started the churn gate (TODO 5a)")
    churn = [r for r in inputs if f"churn-{marker}" in r.get("input", "")]
    expect(churn, "The churn evaluation event didn't start the state machine within 15 seconds")
    expect(churn[0]["status"] == "SUCCEEDED",
           f"The execution started by the event {churn[0]['status']} ({churn[0].get('error')}); does "
           "it receive the detail only (TODO 5b)?")
    print("Evaluation events for the churn model start the gate with just the event detail; other "
          "teams' events are ignored")


{"templates": check_templates, "exports": check_exports, "role": check_role, "gate": check_gate,
 "errors": check_errors, "events": check_events}[step]()
