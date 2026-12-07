"""Checks for the refactoring lab. Usage: check.py addresses|identity|removed|clean|code"""

import re
import subprocess
import sys

from cloudlearn.checks import aws, expect, fail, terraform_resources, workspace

QUEUES = {"orders": "refactor-orders", "payments": "refactor-payments"}
BUCKET = "refactor-legacy-reports"
# Objects created within this many seconds of time_static.deployed belong to version 1.
TOLERANCE = 60
START_OVER = (f"To try again: click Destroy, delete the old bucket with `aws s3 rb s3://{BUCKET}`, click "
              "Reset lab files, and start again from step 1.")

step = sys.argv[1]

if step == "addresses":
    addresses = {r["address"] for r in terraform_resources()}
    expect(addresses, "The state is empty. Apply version 1 first.")
    wanted = [f'module.queue["{key}"].aws_sqs_queue.this' for key in QUEUES]
    wanted += [f'aws_ssm_parameter.url["{key}"]' for key in QUEUES]
    missing = [address for address in wanted if address not in addresses]
    expect(not missing, f"These addresses are not in the state yet: {', '.join(missing)}. Replace main.tf with "
           "version 2, add the moved blocks and Apply.")
    old = sorted(a for a in addresses if a.startswith(("aws_sqs_queue.", "aws_ssm_parameter.url[0]",
                                                         "aws_ssm_parameter.url[1]", "aws_s3_bucket.")))
    expect(not old, f"The state still has version 1 addresses: {', '.join(old)}.")
    print("The state uses version 2's addresses: module.queue[...] and aws_ssm_parameter.url[\"...\"]")

elif step == "identity":
    anchors = terraform_resources("time_static")
    expect(anchors, "time_static.deployed is missing from the state. Keep it in main.tf, unchanged.")
    deployed = int(anchors[0]["values"]["unix"])
    created = {}
    sqs = aws("sqs")
    for name in QUEUES.values():
        try:
            url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
        except sqs.exceptions.QueueDoesNotExist:
            fail(f"Queue {name} does not exist. {START_OVER}")
        created[f"queue {name}"] = int(sqs.get_queue_attributes(
            QueueUrl=url, AttributeNames=["CreatedTimestamp"])["Attributes"]["CreatedTimestamp"])
    names = [f"/refactor/{key}/queue-url" for key in QUEUES]
    parameters = aws("ssm").describe_parameters(ParameterFilters=[{"Key": "Name", "Values": names}])["Parameters"]
    expect(len(parameters) == len(names), f"Expected the parameters {', '.join(names)}. {START_OVER}")
    for parameter in parameters:
        created[f"parameter {parameter['Name']}"] = int(parameter["LastModifiedDate"].timestamp())
    buckets = {b["Name"]: b["CreationDate"] for b in aws("s3").list_buckets().get("Buckets", [])}
    if BUCKET in buckets:
        created[f"bucket {BUCKET}"] = int(buckets[BUCKET].timestamp())
    replaced = {what: when - deployed for what, when in created.items() if when > deployed + TOLERANCE}
    if replaced:
        details = ", ".join(f"{what} ({delta} s later)" for what, delta in sorted(replaced.items()))
        fail(f"These objects were created or rewritten after version 1 was deployed, so they were replaced: "
             f"{details}. Before you apply, the plan should show only moves. {START_OVER}")
    print("Every queue, parameter and the bucket are the objects version 1 created: nothing was replaced")

elif step == "removed":
    names = {b["Name"] for b in aws("s3").list_buckets().get("Buckets", [])}
    expect(BUCKET in names, f"Bucket {BUCKET} no longer exists, but the reporting team still needs it. Use a "
           f"removed block with `lifecycle {{ destroy = false }}`. {START_OVER}")
    managed = [r["address"] for r in terraform_resources("aws_s3_bucket")]
    expect(not managed, f"Terraform still manages the bucket as {', '.join(managed)}.")
    print(f"{BUCKET} still exists, and Terraform no longer manages it")

elif step == "clean":
    run = subprocess.run(["terraform", "plan", "-detailed-exitcode", "-input=false", "-no-color", "-lock=false"],
                         cwd=workspace(), capture_output=True, text=True, timeout=240)
    output = (run.stdout + run.stderr).strip()
    expect(run.returncode != 1, f"terraform plan failed:\n{output[-1500:]}")
    expect(run.returncode == 0, f"terraform plan still wants to change something:\n{output[-1500:]}")
    print("terraform plan finds nothing to do")

elif step == "code":
    code = "\n".join(path.read_text() for path in workspace().glob("*.tf"))
    moved = len(re.findall(r"^\s*moved\s*\{", code, re.MULTILINE))
    removed = len(re.findall(r"^\s*removed\s*\{", code, re.MULTILINE))
    expect(moved >= 4, f"Found {moved} moved block(s); four addresses changed. Keep a moved block for each in "
           "the code: other copies of this configuration need them too.")
    expect(removed >= 1, "There is no removed block. Record the bucket's removal in code, not with "
           "`terraform state rm`.")
    print(f"The refactoring is recorded in code: {moved} moved blocks and {removed} removed block")
