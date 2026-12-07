"""Checks for the fan-out lab. Usage: check.py subscriptions|policies|delivery|outputs"""

import json
import sys
import time
import uuid

from cloudlearn.checks import aws, expect, fail, terraform_output

TOPIC = "fanout-orders"
QUEUES = {"billing": "fanout-billing", "shipping": "fanout-shipping"}

sns = aws("sns")
sqs = aws("sqs")


def topic_arn() -> str:
    arns = [t["TopicArn"] for t in sns.list_topics().get("Topics", []) if t["TopicArn"].endswith(f":{TOPIC}")]
    expect(arns, f"Topic {TOPIC!r} not found. Did you run Apply?")
    return arns[0]


def queue(name: str) -> tuple[str, str]:
    """The URL and ARN of a queue, or a failure that says it is missing."""
    try:
        url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
    except sqs.exceptions.QueueDoesNotExist:
        fail(f"Queue {name!r} not found. Add it to main.tf and Apply.")
    arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    return url, arn


def as_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


step = sys.argv[1]

if step == "subscriptions":
    arn = topic_arn()
    subscriptions = sns.list_subscriptions_by_topic(TopicArn=arn).get("Subscriptions", [])
    endpoints = {s["Endpoint"] for s in subscriptions if s.get("Protocol") == "sqs"}
    for name in QUEUES.values():
        _, queue_arn = queue(name)
        expect(queue_arn in endpoints, f"Queue {name} is not subscribed to {TOPIC}. Add an "
               "aws_sns_topic_subscription with protocol \"sqs\" and the queue's ARN as the endpoint.")
    print(f"Both queues are subscribed to {TOPIC}")

elif step == "policies":
    arn = topic_arn()
    for name in QUEUES.values():
        url, queue_arn = queue(name)
        raw = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["Policy"]).get("Attributes", {}).get("Policy")
        expect(raw, f"Queue {name} has no policy. Attach one with an aws_sqs_queue_policy resource.")
        statements = as_list(json.loads(raw).get("Statement"))
        allowing = []
        for statement in statements:
            principal = statement.get("Principal")
            services = as_list(principal.get("Service")) if isinstance(principal, dict) else []
            actions = as_list(statement.get("Action"))
            if (statement.get("Effect") == "Allow" and "sns.amazonaws.com" in services
                    and any(a in ("sqs:SendMessage", "sqs:*") for a in actions)):
                allowing.append(statement)
        expect(allowing, f"The policy of {name} does not allow the service principal sns.amazonaws.com to "
               "sqs:SendMessage. Check the principals block.")
        for statement in allowing:
            sources = [value for test in statement.get("Condition", {}).values()
                       for key, values in test.items() if key.lower() == "aws:sourcearn" for value in as_list(values)]
            expect(sources, f"The policy of {name} lets any SNS topic in any account send messages. Add a "
                   "condition: test \"ArnEquals\", variable \"aws:SourceArn\", the orders topic's ARN.")
            expect(arn in sources, f"The policy of {name} only allows {sources}; expected the orders topic, {arn}.")
    print("Both queue policies let only the orders topic send messages")

elif step == "delivery":
    arn = topic_arn()
    urls = {name: queue(name)[0] for name in QUEUES.values()}
    order_id = f"check-{uuid.uuid4()}"
    sns.publish(TopicArn=arn, Message=json.dumps({"order_id": order_id, "total": 42}))
    pending = dict(urls)
    deadline = time.monotonic() + 20
    while pending and time.monotonic() < deadline:
        for name, url in list(pending.items()):
            messages = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", [])
            for message in messages:
                body = message["Body"]
                if order_id in body:  # raw delivery, or inside the SNS envelope
                    sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
                    pending.pop(name, None)
    expect(not pending, f"A message published to {TOPIC} did not arrive in: {', '.join(pending)}. "
           "Check the subscriptions.")
    print(f"A test order published to {TOPIC} arrived in {' and '.join(urls)}")

elif step == "outputs":
    urls = terraform_output("queue_urls")
    expect(isinstance(urls, dict), f"queue_urls should be a map, got {type(urls).__name__}: {urls!r}")
    expect(set(urls) == set(QUEUES), f"queue_urls has the keys {sorted(urls)}; expected billing and shipping")
    for key, name in QUEUES.items():
        url, _ = queue(name)
        expect(urls[key] == url, f"queue_urls[{key!r}] is {urls[key]!r}; expected the URL of {name}, {url}")
    account = aws("sts").get_caller_identity()["Account"]
    got = terraform_output("account_id")
    expect(got == account, f"account_id is {got!r}; expected {account}, from data.aws_caller_identity.current.account_id")
    print(f"queue_urls lists both queues and account_id is {account}")
