"""Checks for the custom conditions lab.

Usage: check.py environment|retention|timeouts|postcondition|precondition|check|deployed

Most checks make plans with other variable values and look at how they fail; nothing is applied.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

INVALID = "Invalid value for variable"


def plan(*variables: str) -> tuple[int, str, dict]:
    """Plan with -var values; return the exit code, the output and the saved plan as JSON."""
    with tempfile.TemporaryDirectory() as tmp:
        plan_file = str(Path(tmp) / "check.tfplan")
        args = ["terraform", "plan", "-input=false", "-no-color", "-lock=false", "-refresh=false",
                f"-out={plan_file}", *[f"-var={v}" for v in variables]]
        run = subprocess.run(args, cwd=workspace(), capture_output=True, text=True, timeout=180)
        output = (run.stdout + run.stderr).strip()
        shown = {}
        if run.returncode == 0:
            show = subprocess.run(["terraform", "show", "-json", plan_file], cwd=workspace(),
                                  capture_output=True, text=True, timeout=120)
            shown = json.loads(show.stdout or "{}")
        return run.returncode, output, shown


def expect_rejected(variable: str, todo: str) -> None:
    code, output, _ = plan(variable)
    expect(code != 0 and INVALID in output, f"`-var {variable}` was accepted. {todo}")


def expect_accepted(*variables: str) -> None:
    code, output, _ = plan(*variables)
    expect(INVALID not in output, f"`-var {' -var '.join(variables)}` was rejected, but it is valid:\n{output[-1200:]}")


step = sys.argv[1]

if step == "environment":
    expect_rejected("environment=banana", "Add a validation block to `environment` that accepts only dev, staging "
                    "and prod.")
    expect_rejected("environment=Prod", "Validations are case-sensitive: `Prod` should be rejected.")
    expect_accepted("environment=staging")
    print("environment accepts dev, staging and prod, and nothing else")

elif step == "retention":
    for value in ("0", "15"):
        expect_rejected(f"retention_days={value}", "Add a validation block to `retention_days` that accepts 1 to 14.")
    expect_accepted("retention_days=1")
    expect_accepted("retention_days=13")
    print("retention_days accepts 1 to 14 days")

elif step == "timeouts":
    expect_rejected("visibility_timeout_seconds=20", "Add a validation to `visibility_timeout_seconds` that compares "
                    "it with var.consumer_timeout_seconds (30 by default).")
    expect_rejected("consumer_timeout_seconds=90", "A consumer timeout of 90 s is longer than the visibility timeout "
                    "(60 s), so it should be rejected too.")
    expect_accepted("visibility_timeout_seconds=30")
    print("The visibility timeout can't be shorter than the consumer timeout")

elif step == "postcondition":
    code, output, _ = plan("allowed_account_id=111111111111")
    expect(code != 0, "A plan with allowed_account_id = 111111111111 succeeded, but the credentials belong to "
           "another account. Add a postcondition to data.aws_caller_identity.current.")
    expect("postcondition failed" in output, f"The plan failed, but not because of a postcondition:\n{output[-1200:]}")
    code, output, _ = plan()
    expect("postcondition failed" not in output, f"The postcondition fails with the right account too:\n{output[-1200:]}")
    print("A plan with credentials for the wrong account stops with a clear message")

elif step == "precondition":
    code, output, _ = plan("retention_days=14")
    expect(code != 0 and "precondition failed" in output, "With retention_days = 14 the queue keeps messages as "
           "long as its dead-letter queue, but the plan succeeded. Add a precondition to aws_sqs_queue.main.")
    code, output, _ = plan("retention_days=13")
    expect("precondition failed" not in output, f"The precondition fails even with retention_days = 13:\n{output[-1200:]}")
    print("The queue can't keep messages as long as its dead-letter queue")

elif step == "check":
    code, output, planned = plan()
    expect(code == 0, f"terraform plan failed:\n{output[-1500:]}")
    checks = [c for c in planned.get("checks", []) if c.get("address", {}).get("kind") == "check"]
    named = [c for c in checks if c["address"].get("name") == "oncall_contact"]
    expect(named, "There is no check block named oncall_contact. A plain data source would make the plan fail "
           "while the parameter is missing; a check block only warns.")
    problems = [p.get("message", "") for i in named[0].get("instances", []) for p in i.get("problems", [])]
    expect(named[0].get("status") == "pass", "The check oncall_contact fails: " + ("; ".join(problems) or "unknown")
           + ". Create the parameter: aws ssm put-parameter --name /conditions/oncall --type String "
           "--value orders-team")
    print("check.oncall_contact passes, and it would only warn if the contact went missing")

elif step == "deployed":
    sqs = aws("sqs")
    try:
        url = sqs.get_queue_url(QueueName="conditions-orders")["QueueUrl"]
        dlq_url = sqs.get_queue_url(QueueName="conditions-orders-dlq")["QueueUrl"]
    except sqs.exceptions.QueueDoesNotExist:
        fail("The queues are not deployed. Apply with the default values.")
    attributes = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
    dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    policy = json.loads(attributes.get("RedrivePolicy") or "{}")
    expect(policy.get("deadLetterTargetArn") == dlq_arn, "conditions-orders does not send failed messages to "
           "conditions-orders-dlq.")
    expect(attributes.get("VisibilityTimeout") == "60", f"The visibility timeout is {attributes.get('VisibilityTimeout')} "
           "s; apply with the default values.")
    print("conditions-orders and its dead-letter queue are deployed")
