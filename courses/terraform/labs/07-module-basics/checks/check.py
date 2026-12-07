"""Checks for the module basics lab. Usage: check.py modules|redrive|outputs"""

import json
import sys

from cloudlearn.checks import aws, expect, fail, terraform_output, terraform_resources

QUEUES = {"orders": ("modbasics-orders", 5), "payments": ("modbasics-payments", 3)}

sqs = aws("sqs")


def queue_attributes(name: str) -> dict:
    try:
        url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
    except sqs.exceptions.QueueDoesNotExist:
        fail(f"Queue {name!r} not found. Did you run Apply?")
    attributes = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
    return {"url": url, **attributes}


step = sys.argv[1]

if step == "modules":
    queues = {r["values"].get("name"): r["address"] for r in terraform_resources("aws_sqs_queue")}
    expect(queues, "No queues in the state yet. Click Init and Apply.")
    for module, (name, _) in QUEUES.items():
        for queue in (name, f"{name}-dlq"):
            expect(queue in queues, f"Queue {queue!r} is not in the state. Add `module \"{module}\"`, run Init "
                   "(new modules must be installed) and Apply.")
            expect(queues[queue].startswith(f"module.{module}."),
                   f"{queue} is managed by {queues[queue]}; create it through `module \"{module}\"` instead.")
    print("module.orders and module.payments each create a queue and its dead-letter queue")

elif step == "redrive":
    for name, max_receives in QUEUES.values():
        main = queue_attributes(name)
        dlq = queue_attributes(f"{name}-dlq")
        raw = main.get("RedrivePolicy")
        expect(raw, f"{name} has no redrive policy, so failed messages never leave it. Set redrive_policy in "
               "modules/queue/main.tf.")
        policy = json.loads(raw)
        expect(policy.get("deadLetterTargetArn") == dlq["QueueArn"],
               f"{name} sends failed messages to {policy.get('deadLetterTargetArn')}; expected its own DLQ, "
               f"{dlq['QueueArn']}.")
        expect(int(policy.get("maxReceiveCount", 0)) == max_receives,
               f"{name} allows {policy.get('maxReceiveCount')} receives; expected {max_receives}.")
    print("orders moves messages to its DLQ after 5 receives, payments after 3")

elif step == "outputs":
    urls = terraform_output("queue_urls")
    expect(isinstance(urls, dict) and set(urls) == set(QUEUES),
           f"queue_urls should be a map with the keys orders and payments, got {urls!r}")
    for key, (name, _) in QUEUES.items():
        expected = queue_attributes(name)["url"]
        expect(urls[key] == expected, f"queue_urls[{key!r}] is {urls[key]!r}; expected {expected}, "
               f"from module.{key}.url.")
    dlq = terraform_output("orders_dlq_arn")
    expect(dlq == queue_attributes("modbasics-orders-dlq")["QueueArn"], f"orders_dlq_arn is {dlq!r}; expected the "
           "ARN of modbasics-orders-dlq.")
    print("queue_urls and orders_dlq_arn come from the modules' outputs")
