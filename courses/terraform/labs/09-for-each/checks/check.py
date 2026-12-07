"""Checks for the for_each lab. Usage: check.py queues|dead-letter|outputs"""

import json
import sys

from cloudlearn.checks import aws, expect, fail, terraform_output, terraform_resources

# name -> (retention in days, has a dead-letter queue), as in terraform.tfvars once refunds is added
EXPECTED = {"orders": (4, True), "invoices": (14, True), "reports": (1, False), "refunds": (7, True)}

sqs = aws("sqs")


def attributes(name: str) -> dict | None:
    try:
        url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
    except sqs.exceptions.QueueDoesNotExist:
        return None
    return {"url": url, **sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]}


step = sys.argv[1]

if step == "queues":
    queues = [r for r in terraform_resources("aws_sqs_queue") if not str(r["values"].get("name", "")).endswith("-dlq")]
    expect(queues, "No queues in the state yet. Add for_each to aws_sqs_queue.this and Apply.")
    plain = [r["address"] for r in queues if not isinstance(r.get("index"), str)]
    expect(not plain, f"{', '.join(plain)} is not created by for_each. Use `for_each = var.queues`.")
    for key, (days, _) in EXPECTED.items():
        queue = attributes(f"loops-{key}")
        if queue is None:
            hint = " Add it to terraform.tfvars." if key == "refunds" else ""
            fail(f"Queue loops-{key} not found.{hint} Then Apply.")
        seconds = int(queue.get("MessageRetentionPeriod", 0))
        expect(seconds == days * 86400, f"loops-{key} keeps messages for {seconds} seconds; expected {days} days "
               f"({days * 86400} seconds). Use each.value.retention_days * 86400.")
    print("loops-orders, -invoices, -reports and -refunds come from one for_each, each with its own retention")

elif step == "dead-letter":
    for key, (_, wanted) in EXPECTED.items():
        main = attributes(f"loops-{key}")
        expect(main, f"Queue loops-{key} not found. Apply first.")
        dlq = attributes(f"loops-{key}-dlq")
        if not wanted:
            expect(dlq is None, f"loops-{key}-dlq exists, but {key} has dead_letter = false. Filter the DLQs' "
                   "for_each with `if queue.dead_letter`.")
            expect(not main.get("RedrivePolicy"), f"loops-{key} has a redrive policy, but no dead-letter queue.")
            continue
        expect(dlq, f"loops-{key}-dlq not found. Add aws_sqs_queue.dlq with a filtered for_each, then Apply.")
        policy = json.loads(main.get("RedrivePolicy") or "{}")
        expect(policy.get("deadLetterTargetArn") == dlq["QueueArn"],
               f"loops-{key} does not send failed messages to loops-{key}-dlq.")
    print("Only orders, invoices and refunds have dead-letter queues, and each is wired to its queue")

elif step == "outputs":
    urls = terraform_output("queue_urls")
    expect(isinstance(urls, dict), f"queue_urls should be a map, got {urls!r}. Curly braces make a map: "
           "{ for name, queue in aws_sqs_queue.this : name => queue.url }.")
    expect(set(urls) == set(EXPECTED), f"queue_urls has the keys {sorted(urls)}; expected {sorted(EXPECTED)}.")
    for key in EXPECTED:
        queue = attributes(f"loops-{key}")
        expect(queue and urls[key] == queue["url"], f"queue_urls[{key!r}] is {urls[key]!r}; expected the URL of "
               f"loops-{key}.")
    dlqs = terraform_output("dead_letter_queues")
    expect(isinstance(dlqs, list), f"dead_letter_queues should be a list, got {dlqs!r}. Use [for … : …].")
    wanted = sorted(f"loops-{key}-dlq" for key, (_, dead_letter) in EXPECTED.items() if dead_letter)
    expect(sorted(dlqs) == wanted, f"dead_letter_queues is {dlqs}; expected {wanted}.")
    print("queue_urls maps every key to its URL, and dead_letter_queues lists the three DLQs")
