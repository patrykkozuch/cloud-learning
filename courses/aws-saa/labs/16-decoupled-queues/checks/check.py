"""Checks for the decoupled queues lab.

Usage: check.py fanout|queue-policy|filter|dlq|consumers|delivery
"""

import fnmatch
import json
import sys
import time
import uuid

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

TOPIC = "saa-order-events"
CONSUMERS = ("billing", "shipping")

sns = aws("sns")
sqs = aws("sqs")


def topic_arn():
    for page in sns.get_paginator("list_topics").paginate():
        for topic in page["Topics"]:
            if topic["TopicArn"].split(":")[-1] == TOPIC:
                return topic["TopicArn"]
    fail(f"No SNS topic named {TOPIC}. Run Apply and fix any errors it reports.")


def queue(name):
    try:
        url = sqs.get_queue_url(QueueName=name)["QueueUrl"]
    except ClientError:
        fail(f"No SQS queue named {name}. Run Apply and fix any errors it reports.")
    attributes = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
    return url, attributes


def subscriptions(arn):
    found = {}
    for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=arn):
        for sub in page["Subscriptions"]:
            if sub["Protocol"] == "sqs":
                found[sub["Endpoint"].split(":")[-1]] = sub["SubscriptionArn"]
    return found


def subscription(arn, consumer):
    sub = subscriptions(arn).get(f"saa-{consumer}")
    expect(sub, f"The saa-{consumer} queue is not subscribed to {TOPIC}. Add an aws_sns_topic_subscription with "
           f"protocol = \"sqs\" and endpoint = aws_sqs_queue.work[\"{consumer}\"].arn.")
    return sns.get_subscription_attributes(SubscriptionArn=sub)["Attributes"]


def as_list(value):
    return value if isinstance(value, list) else [value]


def principal_matches(principal, service):
    if principal == "*":
        return True
    if isinstance(principal, dict):
        return "*" in as_list(principal.get("AWS", [])) or service in as_list(principal.get("Service", []))
    return False


def condition_holds(condition, context):
    for operator, tests in condition.items():
        for key, values in tests.items():
            if key.lower() not in context:
                continue  # Keys this check does not model are assumed to match.
            value = context[key.lower()]
            matched = any(fnmatch.fnmatchcase(value, str(v)) for v in as_list(values))
            if matched == ("Not" in operator):
                return False
    return True


def allows(statements, service, source_arn):
    """Would the queue policy let the service send a message on behalf of source_arn?"""
    context = {"aws:sourcearn": source_arn, "aws:sourceaccount": source_arn.split(":")[4]}
    decision = "implicit deny"
    for st in statements:
        if not principal_matches(st.get("Principal"), service):
            continue
        if not any(fnmatch.fnmatchcase("sqs:sendmessage", a.lower()) for a in as_list(st.get("Action", []))):
            continue
        if not condition_holds(st.get("Condition", {}), context):
            continue
        if st.get("Effect") == "Deny":
            return "deny"
        decision = "allow"
    return decision


step = sys.argv[1]

if step == "fanout":
    arn = topic_arn()
    for consumer in CONSUMERS:
        attributes = subscription(arn, consumer)
        expect(attributes.get("RawMessageDelivery") == "true",
               f"The saa-{consumer} subscription wraps messages in an SNS envelope. Set raw_message_delivery = true "
               "so consumers receive the order event itself.")
    print(f"{TOPIC} fans out to saa-billing and saa-shipping with raw message delivery")

elif step == "queue-policy":
    arn = topic_arn()
    other = arn.rsplit(":", 1)[0] + ":some-other-topic"
    for consumer in CONSUMERS:
        _, attributes = queue(f"saa-{consumer}")
        expect(attributes.get("Policy"), f"saa-{consumer} has no queue policy, so SNS cannot deliver to it. Add an "
               "aws_sqs_queue_policy that allows sqs:SendMessage from sns.amazonaws.com.")
        statements = as_list(json.loads(attributes["Policy"]).get("Statement", []))
        expect(allows(statements, "sns.amazonaws.com", arn) == "allow",
               f"The saa-{consumer} queue policy does not allow sns.amazonaws.com to send messages from {TOPIC}.")
        expect(allows(statements, "sns.amazonaws.com", other) != "allow",
               f"The saa-{consumer} queue policy lets any SNS topic send to it. Add a condition on aws:SourceArn "
               "with the topic's ARN.")
    print(f"Only {TOPIC} can send messages to the work queues")

elif step == "filter":
    arn = topic_arn()
    billing = subscription(arn, "billing")
    expect(not billing.get("FilterPolicy"), "Billing must receive every order event; remove its filter policy.")
    shipping = subscription(arn, "shipping")
    policy = json.loads(shipping.get("FilterPolicy") or "{}")
    expect(policy, "Shipping receives every event. Add filter_policy = jsonencode({ event_type = [\"order_placed\"] }) "
           "to its subscription.")
    expect(policy == {"event_type": ["order_placed"]},
           f"Shipping's filter policy is {json.dumps(policy)}; it should match event_type order_placed only.")
    expect(shipping.get("FilterPolicyScope", "MessageAttributes") == "MessageAttributes",
           "The order service sends event_type as a message attribute; keep the filter policy scope on "
           "MessageAttributes.")
    print("Shipping receives only order_placed events; billing receives everything")

elif step == "dlq":
    for consumer in CONSUMERS:
        _, attributes = queue(f"saa-{consumer}")
        redrive = json.loads(attributes.get("RedrivePolicy") or "{}")
        expect(redrive, f"saa-{consumer} has no redrive policy: a message that always fails would be retried until "
               "it expires. Add redrive_policy with a dead-letter queue.")
        target = redrive.get("deadLetterTargetArn", "").split(":")[-1]
        expect(target == f"saa-{consumer}-dlq", f"saa-{consumer} sends failed messages to {target}; use its own "
               f"queue saa-{consumer}-dlq.")
        receives = int(redrive.get("maxReceiveCount", 0))
        expect(3 <= receives <= 10, f"maxReceiveCount is {receives} on saa-{consumer}; allow a few retries (3 to 10) "
               "before a message goes to the dead-letter queue.")
        _, dlq = queue(f"saa-{consumer}-dlq")
        expect(int(dlq.get("MessageRetentionPeriod", 0)) == 1209600,
               f"saa-{consumer}-dlq keeps messages for {int(dlq.get('MessageRetentionPeriod', 0)) // 86400} days. "
               "Keep them for the maximum, 14 days (1209600 seconds), to have time to investigate.")
    print("Messages that fail 3 to 10 times move to each consumer's dead-letter queue, kept for 14 days")

elif step == "consumers":
    for consumer in CONSUMERS:
        _, attributes = queue(f"saa-{consumer}")
        visibility = int(attributes.get("VisibilityTimeout", 30))
        expect(visibility >= 90, f"saa-{consumer} has a {visibility}-second visibility timeout, but processing can "
               "take 90 seconds: messages would reappear and be processed twice. Set visibility_timeout_seconds = 120.")
        wait = int(attributes.get("ReceiveMessageWaitTimeSeconds", 0))
        expect(wait == 20, f"saa-{consumer} uses short polling ({wait} seconds), so idle consumers make many empty, "
               "billed receives. Set receive_wait_time_seconds = 20.")
    print("Both queues hide in-flight messages for longer than processing takes, and use long polling")

elif step == "delivery":
    arn = topic_arn()
    for consumer in CONSUMERS:
        subscription(arn, consumer)
    marker = uuid.uuid4().hex[:8]
    sent = {"order_placed": f"check-{marker}-placed", "order_cancelled": f"check-{marker}-cancelled"}
    for event_type, body in sent.items():
        sns.publish(TopicArn=arn, Message=body,
                    MessageAttributes={"event_type": {"DataType": "String", "StringValue": event_type}})
    expected = {"billing": 2, "shipping": 1}
    received = {}
    for consumer in CONSUMERS:
        url, _ = queue(f"saa-{consumer}")
        bodies = set()
        deadline = time.time() + 8
        extra_poll = True  # one more receive after the expected messages, to catch unwanted ones
        while time.time() < deadline and (len(bodies) < expected[consumer] or extra_poll):
            if len(bodies) >= expected[consumer]:
                extra_poll = False
            messages = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1,
                                           VisibilityTimeout=0).get("Messages", [])
            for message in messages:
                if message["Body"].startswith(f"check-{marker}"):
                    bodies.add(message["Body"])
                    sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
        received[consumer] = bodies
    expect(received["billing"] == set(sent.values()),
           f"Billing received {sorted(received['billing']) or 'nothing'} of the two test events.")
    expect(received["shipping"] == {sent["order_placed"]},
           f"Shipping received {sorted(received['shipping']) or 'nothing'}; it should get only the order_placed event.")
    print("A test order_placed event reached both queues; an order_cancelled event reached billing only")

else:
    fail(f"Unknown step {step}")
