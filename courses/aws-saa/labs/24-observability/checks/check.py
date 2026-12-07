"""Checks for the monitoring and audit lab.

Usage: check.py retention|metrics|alerts|alarms|composite|dashboard|trail|end-to-end
"""

import json
import re
import sys
import time
from urllib.parse import unquote

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

LOG_GROUP = "/saa/orders-api"
NAMESPACE = "SAA/Orders"
TOPIC = "saa-orders-alerts"
QUEUE = "saa-oncall-pages"
ERRORS_ALARM = "saa-orders-errors"
LATENCY_ALARM = "saa-orders-latency"
COMPOSITE = "saa-orders-degraded"
DASHBOARD = "saa-orders"
TRAIL = "saa-orders-audit"
BUCKET = "saa-orders-audit-logs"

OK_LINE = '{"level":"INFO","method":"GET","path":"/orders/42","status":200,"latency_ms":95}'
ERROR_LINE = ('{"level":"ERROR","method":"POST","path":"/orders","status":502,"latency_ms":2140,'
              '"error":"payment provider timeout"}')
NO_LATENCY_LINE = '{"level":"INFO","message":"price cache refreshed"}'

logs = aws("logs")
cw = aws("cloudwatch")
sns = aws("sns")
sqs = aws("sqs")


def document(raw):
    return json.loads(unquote(raw)) if isinstance(raw, str) else raw


def statements(policy):
    found = document(policy or "{}").get("Statement", [])
    return found if isinstance(found, list) else [found]


def as_list(value):
    return value if isinstance(value, list) else [value]


def log_group():
    groups = logs.describe_log_groups(logGroupNamePrefix=LOG_GROUP)["logGroups"]
    group = next((g for g in groups if g["logGroupName"] == LOG_GROUP), None)
    expect(group, f"No log group named {LOG_GROUP}. Run Apply and fix any errors it reports.")
    return group


def metric_filter(metric):
    log_group()
    for item in logs.describe_metric_filters(logGroupName=LOG_GROUP)["metricFilters"]:
        for transformation in item["metricTransformations"]:
            if transformation["metricName"] == metric and transformation["metricNamespace"] == NAMESPACE:
                return item, transformation
    fail(f"No metric filter on {LOG_GROUP} publishes the metric {metric} in the namespace {NAMESPACE}.")


def matched(pattern, lines):
    result = logs.test_metric_filter(filterPattern=pattern, logEventMessages=lines)
    return {lines[match["eventNumber"] - 1] for match in result.get("matches", [])}


def topic_arn():
    for page in sns.get_paginator("list_topics").paginate():
        for topic in page["Topics"]:
            if topic["TopicArn"].rsplit(":", 1)[-1] == TOPIC:
                return topic["TopicArn"]
    fail(f"No SNS topic named {TOPIC}. Run Apply and fix any errors it reports.")


def queue():
    url = sqs.get_queue_url(QueueName=QUEUE)["QueueUrl"]
    attributes = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn", "Policy"])["Attributes"]
    return url, attributes


def drain(url):
    while True:
        messages = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=0).get("Messages", [])
        if not messages:
            return
        for message in messages:
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])


def receive(url, wanted, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        for message in sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=1).get("Messages", []):
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
            try:
                body = json.loads(message["Body"])
            except ValueError:
                body = {"Message": message["Body"]}
            if wanted in (body.get("Subject") or "") + (body.get("Message") or ""):
                return body
    return None


def metric_alarm(name):
    found = cw.describe_alarms(AlarmNames=[name], AlarmTypes=["MetricAlarm"])["MetricAlarms"]
    expect(found, f"No metric alarm named {name}. Run Apply and fix any errors it reports.")
    return found[0]


def composite_alarm():
    found = cw.describe_alarms(AlarmNames=[COMPOSITE], AlarmTypes=["CompositeAlarm"])["CompositeAlarms"]
    expect(found, f"No composite alarm named {COMPOSITE}. Run Apply and fix any errors it reports.")
    return found[0]


def check_alarm(alarm, metric, statistic, threshold, operator, periods, datapoints):
    name = alarm["AlarmName"]
    expect(alarm.get("Namespace") == NAMESPACE and alarm.get("MetricName") == metric,
           f"{name} watches {alarm.get('Namespace')} {alarm.get('MetricName')}. It should watch {NAMESPACE} {metric}.")
    if alarm.get("ExtendedStatistic"):
        fail(f"{name} uses the percentile {alarm['ExtendedStatistic']}. On AWS that's often the better choice, but "
             f"the emulator doesn't compute percentiles: use statistic = \"{statistic}\" in this lab.")
    expect(alarm.get("Statistic") == statistic, f"{name} uses the statistic {alarm.get('Statistic')}. "
           f"Use {statistic}.")
    expect(alarm.get("Period") == 60, f"{name} looks at periods of {alarm.get('Period')} seconds. Use 60.")
    expect(alarm.get("Threshold") == threshold and alarm.get("ComparisonOperator") == operator,
           f"{name} fires when the value is {alarm.get('ComparisonOperator')} {alarm.get('Threshold')}. "
           f"It should fire when it is {operator} {threshold:g}.")
    got = (alarm.get("DatapointsToAlarm") or alarm.get("EvaluationPeriods"), alarm.get("EvaluationPeriods"))
    expect(got == (datapoints, periods), f"{name} fires on {got[0]} of {got[1]} periods. It should fire on "
           f"{datapoints} of {periods}.")
    expect(alarm.get("TreatMissingData") == "notBreaching",
           f"{name} treats missing data as {alarm.get('TreatMissingData', 'missing')}. Minutes without requests "
           "aren't a problem here: use treat_missing_data = \"notBreaching\".")
    expect(not alarm.get("AlarmActions"), f"{name} pages by itself. Remove its alarm_actions: only the composite "
           "alarm should page.")


def alarm_names_in(rule):
    names = re.findall(r"ALARM\(\s*\"?([^\")]+?)\"?\s*\)", rule or "")
    return [name.rsplit(":alarm:", 1)[-1].strip() for name in names]


def dashboard_body():
    try:
        return json.loads(cw.get_dashboard(DashboardName=DASHBOARD)["DashboardBody"])
    except ClientError:
        fail(f"No dashboard named {DASHBOARD}. Run Apply and fix any errors it reports.")


def dashboard_metrics(body):
    found = set()
    for widget in body.get("widgets", []):
        if widget.get("type") != "metric":
            continue
        previous = []
        for row in widget.get("properties", {}).get("metrics", []):
            values = [value for value in row if not isinstance(value, dict)]
            values = [previous[i] if value == "." and i < len(previous) else value for i, value in enumerate(values)]
            previous = values
            if len(values) >= 2:
                found.add((values[0], values[1]))
    return found


def dashboard_alarms(body):
    found = set()
    for widget in body.get("widgets", []):
        if widget.get("type") == "alarm":
            found.update(arn.rsplit(":alarm:", 1)[-1] for arn in widget.get("properties", {}).get("alarms", []))
    return found


def trail():
    ct = aws("cloudtrail")
    found = ct.describe_trails(trailNameList=[TRAIL]).get("trailList", [])
    expect(found, f"No trail named {TRAIL}. Run Apply and fix any errors it reports.")
    return ct, found[0]


def cloudtrail_statement(policy, action):
    for statement in statements(policy):
        principal = statement.get("Principal", {})
        services = as_list(principal.get("Service", [])) if isinstance(principal, dict) else []
        if statement.get("Effect") == "Allow" and "cloudtrail.amazonaws.com" in services \
                and action in as_list(statement.get("Action", [])):
            return statement
    return None


step = sys.argv[1] if len(sys.argv) > 1 else ""

if step == "retention":
    days = log_group().get("retentionInDays")
    expect(days, f"{LOG_GROUP} keeps logs forever, so you pay to store every line ever written. Set "
           "retention_in_days = 30.")
    expect(days == 30, f"{LOG_GROUP} keeps logs for {days} days. The team needs 30.")
    print(f"{LOG_GROUP} keeps logs for 30 days")

elif step == "metrics":
    item, errors = metric_filter("Errors")
    hits = matched(item["filterPattern"], [OK_LINE, ERROR_LINE, NO_LATENCY_LINE])
    expect(hits == {ERROR_LINE}, f"The filter {item['filterName']} should match only lines whose level is ERROR. "
           f"Its pattern {item['filterPattern']!r} matches {len(hits)} of the 3 sample lines (one INFO request, one "
           "ERROR request, one INFO message).")
    expect(errors.get("metricValue") == "1", f"Each error line should add 1 to Errors, not {errors.get('metricValue')!r}.")
    expect(errors.get("defaultValue") == 0, "Set default_value = 0 on the Errors filter, so that minutes with logs "
           "but no errors record a 0 instead of no data.")
    item, latency = metric_filter("Latency")
    hits = matched(item["filterPattern"], [OK_LINE, ERROR_LINE, NO_LATENCY_LINE])
    expect(hits == {OK_LINE, ERROR_LINE}, f"The filter {item['filterName']} should match every line that has a "
           f"latency_ms field, and only those. Its pattern {item['filterPattern']!r} matches {len(hits)} of the 3 "
           "sample lines (two requests with a latency, one message without).")
    expect(latency.get("metricValue") == "$.latency_ms", "Latency should record each line's latency_ms value: set "
           f"value = \"$.latency_ms\", not {latency.get('metricValue')!r}.")
    expect(latency.get("defaultValue") is None, "Remove default_value from the Latency filter: it would record a 0 "
           "for every line without a latency and pull the average down.")
    expect(latency.get("unit") == "Milliseconds", "Set unit = \"Milliseconds\" on the Latency filter so graphs and "
           "alarms show the right unit.")
    print(f"Error lines add 1 to {NAMESPACE} Errors, and every request records its latency in {NAMESPACE} Latency")

elif step == "alerts":
    arn = topic_arn()
    url, attributes = queue()
    subscriptions = sns.list_subscriptions_by_topic(TopicArn=arn)["Subscriptions"]
    expect(any(s["Protocol"] == "sqs" and s["Endpoint"] == attributes["QueueArn"] for s in subscriptions),
           f"{TOPIC} has no SQS subscription for the queue {QUEUE}.")
    allowed = False
    for statement in statements(attributes.get("Policy")):
        principal = statement.get("Principal", {})
        services = as_list(principal.get("Service", [])) if isinstance(principal, dict) else []
        source = [value for test in (statement.get("Condition") or {}).values() if isinstance(test, dict)
                  for key, values in test.items() if key.lower() == "aws:sourcearn" for value in as_list(values)]
        if statement.get("Effect") == "Allow" and "sns.amazonaws.com" in services and arn in source:
            allowed = True
    expect(allowed, f"The queue policy of {QUEUE} must let sns.amazonaws.com send messages, but only from {TOPIC} "
           "(an aws:SourceArn condition). Without a policy, SNS can't deliver to the queue on AWS.")
    drain(url)
    sns.publish(TopicArn=arn, Subject="Test page", Message="Test page from the lab check")
    expect(receive(url, "Test page from the lab check", 10), f"A test message published to {TOPIC} didn't arrive "
           f"in {QUEUE}.")
    print(f"Messages published to {TOPIC} reach the on-call queue {QUEUE}")

elif step == "alarms":
    check_alarm(metric_alarm(ERRORS_ALARM), "Errors", "Sum", 5, "GreaterThanOrEqualToThreshold", 3, 2)
    check_alarm(metric_alarm(LATENCY_ALARM), "Latency", "Average", 1000, "GreaterThanThreshold", 3, 3)
    print(f"{ERRORS_ALARM} fires on 5+ errors a minute in 2 of 3 minutes; {LATENCY_ALARM} on an average above "
          "1 second for 3 minutes; neither pages by itself")

elif step == "composite":
    alarm = composite_alarm()
    rule = alarm.get("AlarmRule", "")
    names = alarm_names_in(rule)
    expect(sorted(names) == sorted([ERRORS_ALARM, LATENCY_ALARM]),
           f"The rule {rule!r} should combine ALARM({ERRORS_ALARM}) and ALARM({LATENCY_ALARM}).")
    operators = set(re.findall(r"\b(AND|OR|NOT)\b", rule))
    expect(operators == {"AND"}, f"The rule {rule!r} should page only when both alarms are in ALARM: join them "
           "with AND.")
    arn = topic_arn()
    expect(arn in alarm.get("AlarmActions", []), f"{COMPOSITE} doesn't notify {TOPIC} when it goes into ALARM.")
    expect(arn in alarm.get("OKActions", []), f"{COMPOSITE} doesn't notify {TOPIC} when it returns to OK. Add "
           "ok_actions so on-call knows when the incident is over.")
    expect(alarm.get("ActionsEnabled", True), f"{COMPOSITE} has its actions disabled.")
    print(f"{COMPOSITE} pages through {TOPIC} only when errors and latency are both in ALARM, and when it's over")

elif step == "dashboard":
    body = dashboard_body()
    metrics = dashboard_metrics(body)
    for metric in ("Errors", "Latency"):
        expect((NAMESPACE, metric) in metrics, f"No metric widget on {DASHBOARD} shows {NAMESPACE} {metric}.")
    alarms = dashboard_alarms(body)
    expect(COMPOSITE in alarms, f"Add an alarm status widget to {DASHBOARD} that shows at least {COMPOSITE}.")
    print(f"{DASHBOARD} graphs errors and latency and shows the alarms' states")

elif step == "trail":
    ct, item = trail()
    expect(item.get("S3BucketName") == BUCKET, f"{TRAIL} delivers to {item.get('S3BucketName')}, not {BUCKET}.")
    expect(item.get("IsMultiRegionTrail"), f"{TRAIL} records only us-east-1. Set is_multi_region_trail = true, so "
           "activity in Regions you don't use is recorded too.")
    expect(item.get("IncludeGlobalServiceEvents"), f"{TRAIL} skips global services such as IAM. Set "
           "include_global_service_events = true.")
    expect(item.get("LogFileValidationEnabled"), f"Turn on enable_log_file_validation for {TRAIL}, so you can prove "
           "that log files weren't changed or deleted.")
    expect(ct.get_trail_status(Name=TRAIL).get("IsLogging"), f"{TRAIL} isn't logging. Set enable_logging = true.")
    try:
        policy = aws("s3").get_bucket_policy(Bucket=BUCKET)["Policy"]
    except ClientError:
        fail(f"{BUCKET} has no bucket policy. On AWS, CloudTrail can't write to a bucket that doesn't allow it.")
    for action in ("s3:GetBucketAcl", "s3:PutObject"):
        statement = cloudtrail_statement(policy, action)
        expect(statement, f"The policy of {BUCKET} doesn't allow cloudtrail.amazonaws.com to {action}.")
        condition_keys = {key.lower() for test in (statement.get("Condition") or {}).values()
                          if isinstance(test, dict) for key in test}
        expect(condition_keys & {"aws:sourcearn", "aws:sourceaccount"}, f"The statement that allows {action} has no "
               "aws:SourceArn condition, so a trail in any account could use your bucket.")
    print(f"{TRAIL} records management events from every Region into {BUCKET}, with log file validation")

elif step == "end-to-end":
    metric_alarm(ERRORS_ALARM)
    metric_alarm(LATENCY_ALARM)
    composite = composite_alarm()
    expect(composite.get("AlarmActions"), f"{COMPOSITE} has no alarm actions, so it can't page anyone.")
    url, _ = queue()
    drain(url)
    stream = f"lab-check-{int(time.time())}"
    logs.create_log_stream(logGroupName=LOG_GROUP, logStreamName=stream)
    now = int(time.time() * 1000)
    events = []
    for minutes_ago in (3, 2, 1, 0):
        for i in range(8):
            line = json.loads(ERROR_LINE)
            line["latency_ms"] = 2300 + 50 * i
            events.append({"timestamp": now - minutes_ago * 60_000 + i, "message": json.dumps(line)})
    logs.put_log_events(logGroupName=LOG_GROUP, logStreamName=stream, logEvents=events)
    print(f"Wrote {len(events)} slow error lines to {LOG_GROUP} (the last 4 minutes)")
    states = {}
    for _ in range(45):
        states = {a["AlarmName"]: a["StateValue"] for a in
                  cw.describe_alarms(AlarmNames=[ERRORS_ALARM, LATENCY_ALARM])["MetricAlarms"]}
        states[COMPOSITE] = composite_alarm()["StateValue"]
        if states[COMPOSITE] == "ALARM":
            break
        time.sleep(2)
    data = cw.get_metric_statistics(Namespace=NAMESPACE, MetricName="Errors", StartTime=time.time() - 600,
                                    EndTime=time.time() + 60, Period=60, Statistics=["Sum"])["Datapoints"]
    expect(data, f"The error lines produced no {NAMESPACE} Errors data. Check the metric filters.")
    for name in (ERRORS_ALARM, LATENCY_ALARM):
        expect(states.get(name) == "ALARM", f"After 90 seconds of errors, {name} is still {states.get(name)}.")
    expect(states[COMPOSITE] == "ALARM", f"Both alarms are in ALARM, but {COMPOSITE} is {states[COMPOSITE]}.")
    print(f"{ERRORS_ALARM} and {LATENCY_ALARM} went into ALARM, and so did {COMPOSITE}")
    # The emulator doesn't run composite alarm actions; send the page the way the alarm would.
    page = receive(url, COMPOSITE, 3)
    if not page:
        sns.publish(TopicArn=composite["AlarmActions"][0], Subject=f'ALARM: "{COMPOSITE}"',
                    Message=json.dumps({"AlarmName": COMPOSITE, "NewStateValue": "ALARM"}))
        page = receive(url, COMPOSITE, 10)
    expect(page, f"The page for {COMPOSITE} didn't reach {QUEUE}.")
    print(f"On-call received the page in {QUEUE}: {page.get('Subject') or COMPOSITE}")

else:
    fail(f"Unknown step {step!r}. {__doc__}")
