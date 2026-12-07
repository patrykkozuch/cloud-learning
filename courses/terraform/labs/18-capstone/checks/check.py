"""Checks for the capstone. Usage: check.py backend|module|environments|wiring|release|validation|tests|clean"""

import json
import re
import subprocess
import sys
import time
import uuid

from cloudlearn.checks import aws, expect, fail, terraform_output, terraform_resources, workspace

NAME = "orders"
ENVIRONMENTS = {"staging": 86400, "prod": 604800}  # environment -> message retention in seconds
DLQ_RETENTION = 1209600
STATE_BUCKET = "capstone-tf-state"

sns = aws("sns")
sqs = aws("sqs")


def topic_arn(env: str) -> str:
    name = f"{NAME}-{env}"
    arns = [t["TopicArn"] for t in sns.list_topics().get("Topics", []) if t["TopicArn"].endswith(f":{name}")]
    expect(arns, f"Topic {name} not found. Did you apply?")
    return arns[0]


def queue_url(name: str) -> str:
    try:
        return sqs.get_queue_url(QueueName=name)["QueueUrl"]
    except sqs.exceptions.QueueDoesNotExist:
        fail(f"Queue {name} not found. Did you apply?")
    return ""


def attributes(url: str) -> dict:
    return sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]


def expect_tags(tags: dict, env: str, what: str) -> None:
    expect(tags.get("project") == "capstone", f"{what} is not tagged project = capstone (its tags: {tags}).")
    expect(tags.get("environment") == env, f"{what} is not tagged environment = {env} (its tags: {tags}).")


def body_text(body: str) -> str:
    """A message body, unwrapped from the SNS envelope when raw delivery is off."""
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        return body.strip()
    return str(parsed.get("Message", body)).strip() if isinstance(parsed, dict) else body.strip()


def run_terraform(*args: str, timeout: int = 240) -> tuple[int, str]:
    run = subprocess.run(["terraform", *args, "-no-color"], cwd=workspace(), capture_output=True, text=True,
                         timeout=timeout)
    return run.returncode, (run.stdout + run.stderr).strip()


step = sys.argv[1]

if step == "backend":
    path = workspace() / ".terraform" / "terraform.tfstate"
    expect(path.is_file(), "The configuration still uses local state. Add an s3 backend, then click Init.")
    backend = json.loads(path.read_text()).get("backend") or {}
    config = backend.get("config") or {}
    expect(backend.get("type") == "s3", f"The configuration uses the {backend.get('type')!r} backend; expected s3.")
    expect(config.get("bucket") == STATE_BUCKET, f"The backend uses the bucket {config.get('bucket')!r}; expected "
           f"{STATE_BUCKET}, which the bootstrap configuration creates.")
    expect(config.get("encrypt") is True, "The backend doesn't encrypt the state: set encrypt = true and click Init.")
    expect(config.get("use_lockfile") is True, "The backend doesn't lock the state: set use_lockfile = true and "
           "click Init.")
    s3 = aws("s3")
    try:
        state = json.loads(s3.get_object(Bucket=STATE_BUCKET, Key=config.get("key", ""))["Body"].read())
    except s3.exceptions.NoSuchKey:
        fail(f"There is no state at s3://{STATE_BUCKET}/{config.get('key')} yet. Apply first.")
    modules = {r.get("module", "") for r in state.get("resources", [])}
    expect(any(m.startswith("module.events") for m in modules), "The state in S3 has no module.events resources yet. "
           "Apply first.")
    print(f"The state is in s3://{STATE_BUCKET}/{config['key']}, encrypted and locked with a lock file")

elif step == "module":
    files = list((workspace() / "modules" / "events").glob("*.tf"))
    expect(files, "There is no module in modules/events.")
    addresses = {r["address"] for r in terraform_resources()}
    for env in ENVIRONMENTS:
        prefix = f'module.events["{env}"].'
        found = {a.removeprefix(prefix).split(".")[0] for a in addresses if a.startswith(prefix)}
        for kind in ("aws_sns_topic", "aws_sqs_queue", "aws_sns_topic_subscription", "aws_sqs_queue_policy"):
            expect(kind in found, f"The state has no {kind} in module.events[\"{env}\"]. Call the module once per "
                   "environment with for_each = var.environments.")
    print("module.events is deployed once for staging and once for prod")

elif step == "environments":
    for env, retention in ENVIRONMENTS.items():
        arn = topic_arn(env)
        expect_tags({t["Key"]: t["Value"] for t in sns.list_tags_for_resource(ResourceArn=arn).get("Tags", [])},
                    env, f"Topic {NAME}-{env}")
        url = queue_url(f"{NAME}-{env}")
        dlq_url = queue_url(f"{NAME}-{env}-dlq")
        queue, dlq = attributes(url), attributes(dlq_url)
        expect(int(queue["MessageRetentionPeriod"]) == retention, f"Queue {NAME}-{env} keeps messages for "
               f"{queue['MessageRetentionPeriod']} s; expected {retention} s in {env}.")
        expect(int(dlq["MessageRetentionPeriod"]) == DLQ_RETENTION, f"Queue {NAME}-{env}-dlq keeps messages for "
               f"{dlq['MessageRetentionPeriod']} s; expected {DLQ_RETENTION} s (14 days).")
        redrive = json.loads(queue.get("RedrivePolicy") or "{}")
        expect(redrive.get("deadLetterTargetArn") == dlq["QueueArn"], f"Queue {NAME}-{env} does not send failed "
               f"messages to {NAME}-{env}-dlq.")
        expect(int(redrive.get("maxReceiveCount", 0)) == 5, f"Queue {NAME}-{env} moves a message to its DLQ after "
               f"{redrive.get('maxReceiveCount')} receives; expected 5.")
        for name, queue_link in ((f"{NAME}-{env}", url), (f"{NAME}-{env}-dlq", dlq_url)):
            expect_tags(sqs.list_queue_tags(QueueUrl=queue_link).get("Tags", {}), env, f"Queue {name}")
    print("staging keeps messages for a day, prod for a week; both have a dead-letter queue and the right tags")

elif step == "wiring":
    token = f"check-{uuid.uuid4()}"
    pending = {}
    for env in ENVIRONMENTS:
        arn = topic_arn(env)
        url = queue_url(f"{NAME}-{env}")
        queue_arn = attributes(url)["QueueArn"]
        subscriptions = [s for s in sns.list_subscriptions_by_topic(TopicArn=arn).get("Subscriptions", [])
                         if s.get("Endpoint") == queue_arn]
        expect(subscriptions, f"Queue {NAME}-{env} is not subscribed to topic {NAME}-{env}.")
        raw = sns.get_subscription_attributes(SubscriptionArn=subscriptions[0]["SubscriptionArn"])["Attributes"]
        expect(raw.get("RawMessageDelivery") == "true", f"The subscription of {NAME}-{env} doesn't use raw message "
               "delivery, so consumers get the SNS envelope instead of the message.")
        policy = json.loads(attributes(url).get("Policy") or "{}")
        sources = json.dumps(policy)
        expect("sns.amazonaws.com" in sources and arn in sources, f"The policy of queue {NAME}-{env} should let only "
               f"topic {NAME}-{env} send to it (principal sns.amazonaws.com, condition aws:SourceArn).")
        sns.publish(TopicArn=arn, Message=token)
        pending[env] = url
    deadline = time.monotonic() + 30
    while pending and time.monotonic() < deadline:
        for env, url in list(pending.items()):
            for message in sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1,
                                               VisibilityTimeout=2).get("Messages", []):
                if token in message["Body"]:
                    sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
                    pending.pop(env, None)
    expect(not pending, f"A message published to the topic did not arrive in the queue in: {', '.join(pending)}.")
    print("Each topic delivers to its own queue: subscribed, allowed by the queue policy, raw delivery")

elif step == "release":
    release = terraform_output("release")
    expect(release == "2.0.0", f"The output release is {release!r}. Deploy 1.0.0 first, then set release = "
           "\"2.0.0\" in terraform.tfvars and apply again.")
    wanted = {"release 1.0.0", "release 2.0.0"}
    for env in ENVIRONMENTS:
        url = queue_url(f"{NAME}-{env}")
        seen = set()
        deadline = time.monotonic() + 20
        while not wanted <= seen and time.monotonic() < deadline:
            for message in sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1,
                                               VisibilityTimeout=2).get("Messages", []):
                seen.add(body_text(message["Body"]))
        missing = sorted(wanted - seen)
        expect(not missing, f"Queue {NAME}-{env} never received {' or '.join(repr(m) for m in missing)}. Each "
               "release must be announced once, after the queue is subscribed: check triggers_replace and "
               "depends_on.")
    print("Both environments heard about release 1.0.0 and release 2.0.0")

elif step == "validation":
    for value, what in (('environments=["staging","qa"]', "an environment called qa"),
                        ("name=Orders_Service", "the name Orders_Service")):
        code, output = run_terraform("plan", "-input=false", "-refresh=false", "-lock=false", f"-var={value}")
        expect("undeclared variable" not in output, f"The root module has no variable {value.split('=')[0]}. Declare "
               "the variables name, environments and release.")
        expect(code != 0 and "Invalid value for variable" in output, f"`terraform plan -var '{value}'` accepted "
               f"{what}. Validate the module's inputs.")
    code, output = run_terraform("plan", "-input=false", "-refresh=false", "-lock=false")
    expect(code == 0, f"terraform plan fails with the default values:\n{output[-1200:]}")
    print("The module rejects unknown environments and badly formed names")

elif step == "tests":
    files = list((workspace() / "tests").glob("*.tftest.hcl"))
    expect(files, "There are no test files in tests/.")
    text = "\n".join(path.read_text() for path in files)
    expect(re.search(r"^\s*mock_provider\s+\"aws\"", text, re.MULTILINE), "The tests should mock the AWS provider "
           "(mock_provider \"aws\"), so they create nothing.")
    expect("expect_failures" in text, "Add a run that checks that bad input is rejected, with expect_failures.")
    code, output = run_terraform("test", "-json", timeout=300)
    summary = {}
    for line in output.splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("type") == "test_summary":
            summary = message["test_summary"]
    expect(summary.get("status") == "pass", f"terraform test does not pass:\n{output[-1500:]}")
    expect(summary.get("passed", 0) >= 3, f"terraform test ran {summary.get('passed', 0)} run block(s); write at "
           "least three.")
    print(f"terraform test passes: {summary['passed']} runs against a mocked provider")

elif step == "clean":
    expect(any(r["address"].startswith("module.events[") for r in terraform_resources()), "Nothing is deployed yet.")
    code, output = run_terraform("plan", "-input=false", "-detailed-exitcode", "-lock-timeout=60s")
    expect(code != 1, f"terraform plan failed:\n{output[-1500:]}")
    expect(code == 0, f"terraform plan still wants to change something. If it announces the release on every "
           f"apply, trigger the announcement only when the release changes.\n{output[-1500:]}")
    print("terraform plan finds nothing to do")
