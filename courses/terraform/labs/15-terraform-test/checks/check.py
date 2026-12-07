"""Checks for the terraform test lab. Usage: check.py unit|mutants|integration

Every step runs the learner's tests against a fresh copy of the module from the lab's starter files,
so a change to main.tf can't make a test pass. `mutants` breaks that copy on purpose in several
ways and runs the unit tests against each broken copy: a good test suite fails for every one.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

MODULE_DIR = Path(os.environ["LAB_DIR"]) / "starter"
UNIT = "tests/unit.tftest.hcl"
INTEGRATION = "tests/integration.tftest.hcl"
UNIT_RUNS = ["dlq_by_default", "no_dlq_when_disabled", "redrive_points_at_dlq", "rejects_bad_names",
             "rejects_too_many_receives"]
QUEUES = ["tftest-orders", "tftest-orders-dlq"]

# What breaks, the text in main.tf, the broken text, and the run that should notice.
MUTANTS = [
    ("the module creates a DLQ even when dead_letter = false",
     "count = var.dead_letter ? 1 : 0", "count = 1", "no_dlq_when_disabled"),
    ("dlq_arn is an empty string instead of null when there is no DLQ",
     "value       = one(aws_sqs_queue.dlq[*].arn)", 'value       = try(aws_sqs_queue.dlq[0].arn, "")',
     "no_dlq_when_disabled"),
    ("the redrive policy names the DLQ's URL instead of its ARN",
     "deadLetterTargetArn = one(aws_sqs_queue.dlq[*].arn)", "deadLetterTargetArn = one(aws_sqs_queue.dlq[*].url)",
     "redrive_points_at_dlq"),
    ("maxReceiveCount is always 5, whatever var.max_receive_count says",
     "maxReceiveCount     = var.max_receive_count", "maxReceiveCount     = 5", "redrive_points_at_dlq"),
    ("var.name accepts any name",
     'condition     = can(regex("^[a-z0-9-]{3,40}$", var.name))', "condition     = var.name != null",
     "rejects_bad_names"),
    ("var.max_receive_count accepts any number",
     "condition     = var.max_receive_count >= 1 && var.max_receive_count <= 20",
     "condition     = var.max_receive_count != null", "rejects_too_many_receives"),
]


def run_tests(test_file: str, main_tf: str, timeout: int = 120) -> dict:
    """Run one test file against a copy of the module; return the declared runs, results and errors."""
    root = workspace()
    expect((root / ".terraform").is_dir() and (root / ".terraform.lock.hcl").is_file(), "Click **Init** first.")
    expect((root / test_file).is_file(), f"{test_file} is missing. Click Reset lab files to get it back.")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)
        shutil.copy(MODULE_DIR / "versions.tf", copy)
        (copy / "main.tf").write_text(main_tf)
        shutil.copy(root / ".terraform.lock.hcl", copy)
        shutil.copytree(root / "tests", copy / "tests")
        # The copy shares the workspace's .terraform directory, so it needs no terraform init.
        env = {**os.environ, "TF_DATA_DIR": str(root / ".terraform")}
        run = subprocess.run(["terraform", "test", "-no-color", "-json", f"-filter={test_file}"], cwd=copy,
                             env=env, capture_output=True, text=True, timeout=timeout)
    result = {"declared": [], "status": {}, "errors": [], "summary": None}
    for line in (run.stdout + run.stderr).splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            if line.strip():
                result["errors"].append(line.strip())
            continue
        if message.get("type") == "test_abstract":
            result["declared"] = message["test_abstract"].get(test_file, [])
        elif message.get("type") == "test_run" and message["test_run"].get("progress") == "complete":
            result["status"][message["test_run"]["run"]] = message["test_run"].get("status")
        elif message.get("type") == "diagnostic" and message["diagnostic"].get("severity") == "error":
            where = f'run "{message["@testrun"]}": ' if message.get("@testrun") else ""
            diagnostic = message["diagnostic"]
            result["errors"].append(f"{where}{diagnostic.get('summary')}. {diagnostic.get('detail', '')}".strip())
        elif message.get("type") == "test_summary":
            result["summary"] = message["test_summary"].get("status")
    return result


def report(result: dict) -> str:
    failed = [f"{name} ({status})" for name, status in result["status"].items() if status != "pass"]
    lines = [f"Runs that did not pass: {', '.join(failed)}."] if failed else []
    lines += result["errors"][:4]
    return "\n".join(lines)[-1500:]


def module() -> str:
    return (MODULE_DIR / "main.tf").read_text()


def changed_note() -> str:
    mine = workspace() / "main.tf"
    if mine.is_file() and mine.read_text() != module():
        return (" Note: the checks test the original main.tf, and yours is different. Undo your changes to "
                "main.tf so that you see the same results.")
    return ""


step = sys.argv[1]

if step == "unit":
    text = (workspace() / UNIT).read_text() if (workspace() / UNIT).is_file() else ""
    expect(re.search(r'^\s*mock_provider\s+"aws"', text, re.MULTILINE), f'{UNIT} must keep `mock_provider "aws" {{}}`: '
           "unit tests shouldn't create real queues.")
    result = run_tests(UNIT, module())
    missing = [name for name in UNIT_RUNS if name not in result["declared"]]
    expect(not missing, f"{UNIT} has no run block named {', '.join(missing)} yet. Replace each TODO with a run block "
           "of that name.")
    expect(result["summary"] == "pass", f"The unit tests fail.{changed_note()}\n{report(result)}")
    print(f"All {len(result['declared'])} unit tests pass, with a mocked AWS provider")

elif step == "mutants":
    original = run_tests(UNIT, module())
    expect(original["summary"] == "pass", "The unit tests don't pass yet against the original module, so they can't "
           "judge broken ones. Make the previous check pass first.")
    survivors = []
    for what, text, broken, catcher in MUTANTS:
        expect(module().count(text) == 1, f"The lab's module no longer contains {text!r}.")
        result = run_tests(UNIT, module().replace(text, broken))
        statuses = set(result["status"].values())
        if not statuses:
            fail(f"The tests could not run against the copy where {what}:\n{report(result)}")
        if not statuses & {"fail", "error"}:
            survivors.append(f"- {what} (a job for run \"{catcher}\")")
    if survivors:
        fail(f"Your unit tests still pass when the module is broken like this ({len(survivors)} of {len(MUTANTS)}):\n"
             + "\n".join(survivors) + "\nAdd or sharpen the run blocks that should notice.")
    print(f"The unit tests catch all {len(MUTANTS)} broken copies of the module")

elif step == "integration":
    text = (workspace() / INTEGRATION).read_text() if (workspace() / INTEGRATION).is_file() else ""
    expect("mock_provider" not in text, "The integration test must use the real provider: remove mock_provider "
           f"from {INTEGRATION}.")
    asserts = len(re.findall(r"^\s*assert\s*\{", text, re.MULTILINE))
    expect(asserts >= 2, f"{INTEGRATION} has {asserts} assert block(s). Add the second one: the real queue's "
           "redrive policy points at output.dlq_arn.")
    result = run_tests(INTEGRATION, module(), timeout=840)
    expect(result["status"].get("creates_queue_with_dlq") == "pass", "The integration test does not pass."
           f"{changed_note()}\n{report(result)}")
    urls = aws("sqs").list_queues(QueueNamePrefix="tftest-orders").get("QueueUrls", [])
    left = [name for name in QUEUES if any(url.endswith(f"/{name}") for url in urls)]
    expect(not left, f"terraform test should destroy what it creates, but these queues are still there: "
           f"{', '.join(left)}. Find their URLs with `aws sqs list-queues` and delete them with "
           "`aws sqs delete-queue --queue-url <url>`.")
    print("The integration test created real queues in the emulator, passed, and destroyed them again")
