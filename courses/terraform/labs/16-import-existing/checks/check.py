"""Checks for the import lab. Usage: check.py parameter|topic|buckets|clean|code

Each resource carries evidence that it was imported, not recreated or overwritten: the parameter's
version, the topic's subscription and the files in the buckets.
"""

import re
import subprocess
import sys

from cloudlearn.checks import aws, expect, fail, terraform_resources, workspace

PARAMETER = "/legacy/db-host"
TOPIC = "legacy-alerts"
BUCKETS = {"reports": "cloudlearn-legacy-reports", "exports": "cloudlearn-legacy-exports"}
CREATE = "Click **Create hand-made resources** first."


def managed(address: str, todo: str) -> dict:
    found = [r for r in terraform_resources() if r["address"] == address]
    expect(found, f"{address} is not in the state yet. {todo}")
    return found[0]["values"]


def team_tag(tags: dict | None, what: str) -> None:
    expect((tags or {}).get("team") == "data", f"{what} has lost its tag team = data. Add the tag to the resource "
           "block and Apply again: the plan before an import should change nothing.")


step = sys.argv[1]

if step == "parameter":
    ssm = aws("ssm")
    try:
        parameter = ssm.get_parameter(Name=PARAMETER)["Parameter"]
    except ssm.exceptions.ParameterNotFound:
        fail(f"Parameter {PARAMETER} not found. {CREATE}")
    managed("aws_ssm_parameter.db_host", "Fix its resource block until the plan shows only the import, then Apply.")
    if parameter["Version"] != 1:
        fail(f"{PARAMETER} is at version {parameter['Version']}: it was overwritten after the import, because the "
             "resource block did not match it. To try again: `terraform state rm aws_ssm_parameter.db_host`, "
             f"`aws ssm delete-parameter --name {PARAMETER}`, click Create hand-made resources, and plan until "
             "the plan shows only the import.")
    tags = {t["Key"]: t["Value"] for t in ssm.list_tags_for_resource(
        ResourceType="Parameter", ResourceId=PARAMETER).get("TagList", [])}
    team_tag(tags, PARAMETER)
    print(f"{PARAMETER} is managed by Terraform, and still at version 1: imported without a change")

elif step == "topic":
    sns = aws("sns")
    arns = [t["TopicArn"] for t in sns.list_topics().get("Topics", []) if t["TopicArn"].endswith(f":{TOPIC}")]
    expect(arns, f"Topic {TOPIC} not found. {CREATE}")
    values = managed("aws_sns_topic.alerts", "Write its import block, let terraform plan -generate-config-out write "
                     "the resource block, tidy it up, and Apply once the plan shows only imports.")
    expect(values.get("arn") == arns[0], f"aws_sns_topic.alerts is {values.get('arn')}, not {arns[0]}.")
    subscriptions = sns.list_subscriptions_by_topic(TopicArn=arns[0]).get("Subscriptions", [])
    expect(subscriptions, f"{TOPIC} has lost its email subscription, so it was deleted and created again. To try "
           f"again: `terraform state rm aws_sns_topic.alerts`, `aws sns delete-topic --topic-arn {arns[0]}`, click "
           "Create hand-made resources, and plan until the plan shows only the import.")
    attributes = sns.get_topic_attributes(TopicArn=arns[0])["Attributes"]
    expect(attributes.get("DisplayName") == "Legacy alerts", f"The topic's display name is now "
           f"{attributes.get('DisplayName')!r}. Set display_name = \"Legacy alerts\" and Apply again.")
    tags = {t["Key"]: t["Value"] for t in sns.list_tags_for_resource(ResourceArn=arns[0]).get("Tags", [])}
    team_tag(tags, TOPIC)
    print(f"{TOPIC} is managed by Terraform, with its subscription and settings intact")

elif step == "buckets":
    s3 = aws("s3")
    existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
    for key, name in BUCKETS.items():
        expect(name in existing, f"Bucket {name} not found. {CREATE}")
        values = managed(f'aws_s3_bucket.legacy["{key}"]', "Import both buckets with one import block and for_each, "
                         "write the resource block, and Apply once the plan shows only imports.")
        expect(values.get("bucket") == name, f'aws_s3_bucket.legacy["{key}"] is the bucket {values.get("bucket")}, '
               f"not {name}.")
        objects = s3.list_objects_v2(Bucket=name).get("Contents", [])
        expect(any(o["Key"] == "README.txt" for o in objects), f"README.txt is missing from {name}, so the bucket "
               "was emptied or created again.")
        try:
            tags = {t["Key"]: t["Value"] for t in s3.get_bucket_tagging(Bucket=name).get("TagSet", [])}
        except s3.exceptions.ClientError:
            tags = {}
        team_tag(tags, name)
    print("Both buckets are managed by Terraform, through one import block with for_each")

elif step == "clean":
    run = subprocess.run(["terraform", "plan", "-detailed-exitcode", "-input=false", "-no-color", "-lock=false"],
                         cwd=workspace(), capture_output=True, text=True, timeout=240)
    output = (run.stdout + run.stderr).strip()
    expect(run.returncode != 1, f"terraform plan failed:\n{output[-1500:]}")
    expect(run.returncode == 0, f"terraform plan still wants to import or change something:\n{output[-1500:]}")
    print("terraform plan finds nothing to do: the configuration matches what is in AWS")

elif step == "code":
    files = {path.name: path.read_text() for path in workspace().glob("*.tf")}
    code = "\n".join(files.values())
    blocks = re.findall(r"^import\s*\{(.*?)^\}", code, re.MULTILINE | re.DOTALL)
    expect(len(blocks) >= 3, f"Found {len(blocks)} import block(s); expected three: the parameter, the topic and "
           "the buckets. Keep them in the code: they record what was imported.")
    expect(any("for_each" in block for block in blocks), "Import the two buckets with one import block that uses "
           "for_each = local.legacy_buckets.")
    generated = [name for name, text in files.items() if "__generated__" in text]
    expect(not generated, f"{', '.join(generated)} still holds generated configuration. Move the tidied-up resource "
           "block into main.tf and delete the file.")
    print(f"The imports are recorded in code: {len(blocks)} import blocks, one with for_each")
