"""Checks for the cost visibility lab.

Usage: check.py topic|budget|alerts|guardrail|anomalies
"""

import json
import sys
from urllib.parse import unquote

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

TOPIC = "saa-cost-alerts"
BUDGET = "saa-orders-monthly"
TAG_FILTER = "user:CostCenter$orders"
EMAIL = "finops@example.com"
GUARDRAIL = "saa-deny-expensive-launches"
DEVELOPERS = "saa-developers"
EXECUTION_ROLE = "saa-budgets-actions"
MONITOR = "saa-services"
PUBLISHERS = {"budgets.amazonaws.com": "AWS Budgets", "costalerts.amazonaws.com": "Cost Anomaly Detection"}

sns = aws("sns")
budgets = aws("budgets")
ce = aws("ce")
ACCOUNT = aws("sts").get_caller_identity()["Account"]


def as_list(value):
    return value if isinstance(value, list) else [value]


def topic_arn():
    for page in sns.get_paginator("list_topics").paginate():
        for topic in page["Topics"]:
            if topic["TopicArn"].rsplit(":", 1)[-1] == TOPIC:
                return topic["TopicArn"]
    fail(f"No SNS topic named {TOPIC}. Run Apply and fix any errors it reports.")


def budget():
    try:
        return budgets.describe_budget(AccountId=ACCOUNT, BudgetName=BUDGET)["Budget"]
    except ClientError:
        fail(f"No budget named {BUDGET}. Run Apply and fix any errors it reports.")


def subscribers(notification):
    try:
        found = budgets.describe_subscribers_for_notification(AccountId=ACCOUNT, BudgetName=BUDGET,
                                                              Notification=notification)["Subscribers"]
    except ClientError:
        return set()
    return {(s["SubscriptionType"], s["Address"]) for s in found}


def find_notification(kind, threshold):
    for notification in budgets.describe_notifications_for_budget(AccountId=ACCOUNT, BudgetName=BUDGET).get(
            "Notifications", []):
        if notification.get("NotificationType") == kind and float(notification.get("Threshold", 0)) == threshold:
            expect(notification.get("ComparisonOperator") == "GREATER_THAN",
                   f"The {kind.lower()} alert at {threshold:g}% should fire when spend is GREATER_THAN the threshold.")
            expect(notification.get("ThresholdType", "PERCENTAGE") == "PERCENTAGE",
                   f"Express the {kind.lower()} alert's threshold as a PERCENTAGE of the budget.")
            return notification
    fail(f"{BUDGET} has no {kind} notification at {threshold:g}% of the budget.")


def dimensions(expression):
    """Every Dimensions test in an anomaly threshold expression, wherever it is nested."""
    found = []
    if isinstance(expression, dict):
        if "Dimensions" in expression:
            found.append(expression["Dimensions"])
        for key in ("And", "Or"):
            for item in expression.get(key) or []:
                found.extend(dimensions(item))
        if expression.get("Not"):
            found.extend(dimensions(expression["Not"]))
    return found


step = sys.argv[1] if len(sys.argv) > 1 else ""

if step == "topic":
    arn = topic_arn()
    policy = json.loads(unquote(sns.get_topic_attributes(TopicArn=arn)["Attributes"].get("Policy") or "{}"))
    for principal, name in PUBLISHERS.items():
        allowed = None
        for statement in as_list(policy.get("Statement", [])):
            services = statement.get("Principal", {})
            services = as_list(services.get("Service", [])) if isinstance(services, dict) else []
            actions = [action.lower() for action in as_list(statement.get("Action", []))]
            if statement.get("Effect") == "Allow" and principal in services and \
                    ("sns:publish" in actions or "sns:*" in actions):
                allowed = statement
        expect(allowed, f"The policy of {TOPIC} doesn't let {name} ({principal}) publish to it.")
        keys = {key.lower() for test in (allowed.get("Condition") or {}).values() if isinstance(test, dict)
                for key in test}
        expect(keys & {"aws:sourceaccount", "aws:sourcearn"}, f"The statement for {name} has no aws:SourceAccount "
               "condition, so the service could publish to your topic on behalf of any account.")
    print(f"AWS Budgets and Cost Anomaly Detection can publish to {TOPIC}, for this account only")

elif step == "budget":
    item = budget()
    expect(item.get("BudgetType") == "COST", f"{BUDGET} is a {item.get('BudgetType')} budget. It should track COST.")
    limit = item.get("BudgetLimit", {})
    expect(float(limit.get("Amount", 0)) == 2000 and limit.get("Unit") == "USD",
           f"{BUDGET} is {limit.get('Amount')} {limit.get('Unit')}. The team's budget is 2000 USD.")
    expect(item.get("TimeUnit") == "MONTHLY", f"{BUDGET} resets {item.get('TimeUnit', '').lower()}. Use MONTHLY.")
    tags = (item.get("CostFilters") or {}).get("TagKeyValue", [])
    expect(TAG_FILTER in tags, f"{BUDGET} should count only costs tagged CostCenter = orders: add a cost filter "
           f"named TagKeyValue with the value {TAG_FILTER!r}.")
    print(f"{BUDGET} tracks 2,000 USD a month of costs tagged CostCenter = orders")

elif step == "alerts":
    budget()
    arn = topic_arn()
    forecast = subscribers(find_notification("FORECASTED", 80))
    expect(("SNS", arn) in forecast, f"The forecast alert at 80% doesn't notify {TOPIC}.")
    actual = subscribers(find_notification("ACTUAL", 100))
    expect(("SNS", arn) in actual, f"The alert at 100% of actual spend doesn't notify {TOPIC}.")
    expect(("EMAIL", EMAIL) in actual, f"The alert at 100% of actual spend doesn't email {EMAIL}.")
    print(f"A forecast above 80% alerts {TOPIC}; actual spend above 100% alerts {TOPIC} and {EMAIL}")

elif step == "guardrail":
    budget()
    arn = topic_arn()
    actions = budgets.describe_budget_actions_for_budget(AccountId=ACCOUNT, BudgetName=BUDGET).get("Actions", [])
    expect(actions, f"{BUDGET} has no budget action.")
    action = next((a for a in actions if a.get("ActionType") == "APPLY_IAM_POLICY"), None)
    expect(action, f"The budget action should be APPLY_IAM_POLICY, not {actions[0].get('ActionType')}.")
    threshold = action.get("ActionThreshold", {})
    expect(action.get("NotificationType") == "ACTUAL" and float(threshold.get("ActionThresholdValue", 0)) == 120
           and threshold.get("ActionThresholdType") == "PERCENTAGE",
           "The action should run when ACTUAL spend reaches 120% (PERCENTAGE) of the budget.")
    expect(action.get("ApprovalModel") == "AUTOMATIC", "The action waits for someone to approve it. Use the "
           "AUTOMATIC approval model, so it applies at night and at weekends too.")
    definition = action.get("Definition", {}).get("IamActionDefinition", {})
    expect(definition.get("PolicyArn", "").endswith(f":policy/{GUARDRAIL}"),
           f"The action should attach the policy {GUARDRAIL}, not {definition.get('PolicyArn')}.")
    expect(definition.get("Roles") == [DEVELOPERS], f"The action should attach the policy to the role {DEVELOPERS} "
           f"only, not {definition.get('Roles')}.")
    expect(action.get("ExecutionRoleArn", "").endswith(f":role/{EXECUTION_ROLE}"),
           f"AWS Budgets should run the action as the role {EXECUTION_ROLE}.")
    expect({"SubscriptionType": "SNS", "Address": arn} in action.get("Subscribers", []),
           f"The action doesn't tell anyone it ran: add {TOPIC} as a subscriber.")
    print(f"At 120% of the budget, {GUARDRAIL} is attached to {DEVELOPERS} automatically and {TOPIC} is told")

elif step == "anomalies":
    arn = topic_arn()
    monitors = [m for m in ce.get_anomaly_monitors().get("AnomalyMonitors", []) if m.get("MonitorName") == MONITOR]
    expect(monitors, f"No cost anomaly monitor named {MONITOR}.")
    monitor = monitors[0]
    expect(monitor.get("MonitorType") == "DIMENSIONAL" and monitor.get("MonitorDimension") == "SERVICE",
           f"{MONITOR} should watch each AWS service: a DIMENSIONAL monitor with the dimension SERVICE.")
    subscriptions = [s for s in ce.get_anomaly_subscriptions().get("AnomalySubscriptions", [])
                     if monitor["MonitorArn"] in s.get("MonitorArnList", [])]
    expect(subscriptions, f"No alert subscription uses the monitor {MONITOR}.")
    item = subscriptions[0]
    expect(item.get("Frequency") == "IMMEDIATE", f"Alerts are sent {item.get('Frequency', '').lower()}. Send them "
           "IMMEDIATE-ly — which requires an SNS topic, not email.")
    expect({"Type": "SNS", "Address": arn} in item.get("Subscribers", []), f"Anomaly alerts don't go to {TOPIC}.")
    expression = item.get("ThresholdExpression") or {}
    tests = {(d.get("Key"), tuple(d.get("MatchOptions", [])), tuple(d.get("Values", []))) for d in dimensions(expression)}
    wanted = {("ANOMALY_TOTAL_IMPACT_ABSOLUTE", ("GREATER_THAN_OR_EQUAL",), ("100",)),
              ("ANOMALY_TOTAL_IMPACT_PERCENTAGE", ("GREATER_THAN_OR_EQUAL",), ("20",))}
    expect(wanted <= tests and "And" in expression, "Alert only on anomalies of at least $100 AND at least 20%: an "
           "`and` of two dimensions, ANOMALY_TOTAL_IMPACT_ABSOLUTE >= 100 and ANOMALY_TOTAL_IMPACT_PERCENTAGE >= 20.")
    print(f"{MONITOR} watches every service, and anomalies of $100 and 20% or more reach {TOPIC} immediately")

else:
    fail(f"Unknown step {step!r}. {__doc__}")
