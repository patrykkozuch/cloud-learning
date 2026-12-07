# Monitor and audit the order service

The order API writes one JSON line per request to the log group `/saa/orders-api`, and nobody
looks at it. The logs are kept forever. Last week a payment provider outage broke checkout for 40
minutes before a customer called. The team wants CloudWatch to tell them first — but without
paging the on-call engineer for every short burst of errors during a deployment. The security team
also wants a record of every API call in the account, in every Region, that would show if anyone
tampered with it.

| # | Requirement |
|---|---|
| 1 | `/saa/orders-api` keeps logs for **30 days** |
| 2 | **Metric filters** publish two metrics in the namespace `SAA/Orders`: **Errors** (1 for each `ERROR` line, 0 in minutes without errors) and **Latency** (each line's `latency_ms`, in milliseconds) |
| 3 | The SNS topic `saa-orders-alerts` delivers to the on-call queue `saa-oncall-pages`, and only that topic can send to the queue |
| 4 | The alarm `saa-orders-errors` fires on **5 or more errors a minute in 2 of the last 3 minutes**; `saa-orders-latency` on an **average latency above 1,000 ms for 3 minutes in a row**. Minutes without requests aren't a problem, and neither alarm pages by itself |
| 5 | The **composite alarm** `saa-orders-degraded` pages through the topic when **both** alarms are in ALARM, and again when it's over |
| 6 | The dashboard `saa-orders` graphs errors and latency and shows the alarms |
| 7 | The trail `saa-orders-audit` records management events from **every Region**, including global services such as IAM, into `saa-orders-audit-logs`, with **log file validation** |

```mermaid
flowchart LR
  api[Order API] -->|JSON lines| lg[(Log group<br/>/saa/orders-api)]
  lg -->|metric filters| errors[Errors] & latency[Latency]
  errors --> ea{{saa-orders-errors}}
  latency --> la{{saa-orders-latency}}
  ea & la -->|both in ALARM| comp{{saa-orders-degraded}}
  comp -->|ALARM and OK| topic[SNS topic<br/>saa-orders-alerts] --> pages[[On-call queue<br/>saa-oncall-pages]]
  calls[API calls in every Region] --> trail[CloudTrail<br/>saa-orders-audit] --> bucket[(S3<br/>saa-orders-audit-logs)]
```

## Steps

**1. Keep 30 days of logs, and turn lines into metrics.** In `monitoring.tf`, add
`retention_in_days = 30` to the log group, then add two metric filters. A pattern in braces
matches JSON: `$.level` selects the `level` field, and `$.latency_ms = *` matches every line that
has a `latency_ms` field. The error filter records a 0 when a minute has logs but no errors, so
the graph shows zeros instead of gaps; the latency filter has no default, because zeros would pull
the average down.

```hcl
resource "aws_cloudwatch_log_metric_filter" "errors" {
  name           = "saa-orders-errors"
  log_group_name = aws_cloudwatch_log_group.api.name
  pattern        = "{ $.level = \"ERROR\" }"

  metric_transformation {
    namespace     = "SAA/Orders"
    name          = "Errors"
    value         = "1"
    default_value = "0"
    unit          = "Count"
  }
}

resource "aws_cloudwatch_log_metric_filter" "latency" {
  name           = "saa-orders-latency"
  log_group_name = aws_cloudwatch_log_group.api.name
  pattern        = "{ $.latency_ms = * }"

  metric_transformation {
    namespace = "SAA/Orders"
    name      = "Latency"
    value     = "$.latency_ms"
    unit      = "Milliseconds"
  }
}
```

**2. Create the alerts topic.** The on-call team's paging tool reads the queue `saa-oncall-pages`
(in `app.tf`). Subscribe it to a new topic, and let only that topic send to the queue:

```hcl
resource "aws_sns_topic" "alerts" {
  name = "saa-orders-alerts"
}

resource "aws_sns_topic_subscription" "pages" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.pages.arn
}

resource "aws_sqs_queue_policy" "pages" {
  queue_url = aws_sqs_queue.pages.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AlertsTopicSendsPages"
      Effect    = "Allow"
      Principal = { Service = "sns.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.pages.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_sns_topic.alerts.arn } }
    }]
  })
}
```

**3. Alarm on each signal.** `evaluation_periods` (N) and `datapoints_to_alarm` (M) make an alarm
fire when M of the last N periods breach: 2 of 3 tolerates a single bad minute, 3 of 3 requires a
sustained problem. `notBreaching` treats minutes without data as fine. Neither alarm has
`alarm_actions`: they show up on the dashboard, and the composite alarm decides when to page.

```hcl
resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = "saa-orders-errors"
  alarm_description   = "5 or more errors a minute in 2 of the last 3 minutes"
  namespace           = "SAA/Orders"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
}

resource "aws_cloudwatch_metric_alarm" "latency" {
  alarm_name          = "saa-orders-latency"
  alarm_description   = "Average latency above 1 second for 3 minutes in a row"
  namespace           = "SAA/Orders"
  metric_name         = "Latency"
  statistic           = "Average"
  period              = 60
  evaluation_periods  = 3
  datapoints_to_alarm = 3
  threshold           = 1000
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
}
```

**4. Page only when customers are affected.** A composite alarm combines other alarms' states
with `AND`, `OR` and `NOT`. This one pages when errors and slow responses happen together, and
sends an OK message when the incident is over:

```hcl
resource "aws_cloudwatch_composite_alarm" "degraded" {
  alarm_name        = "saa-orders-degraded"
  alarm_description = "Customers are affected: errors and slow responses at the same time"
  alarm_rule        = "ALARM(${aws_cloudwatch_metric_alarm.errors.alarm_name}) AND ALARM(${aws_cloudwatch_metric_alarm.latency.alarm_name})"
  alarm_actions     = [aws_sns_topic.alerts.arn]
  ok_actions        = [aws_sns_topic.alerts.arn]
}
```

**5. Build the dashboard.** A dashboard is a JSON document of widgets. This one graphs errors,
average and p99 latency, and the three alarms' states:

```hcl
resource "aws_cloudwatch_dashboard" "orders" {
  dashboard_name = "saa-orders"
  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "Errors per minute"
          region  = "us-east-1"
          stat    = "Sum"
          period  = 60
          metrics = [["SAA/Orders", "Errors"]]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6
        properties = {
          title  = "Latency (ms)"
          region = "us-east-1"
          period = 60
          metrics = [
            ["SAA/Orders", "Latency", { stat = "Average" }],
            ["SAA/Orders", "Latency", { stat = "p99" }],
          ]
        }
      },
      {
        type   = "alarm"
        x      = 0
        y      = 6
        width  = 24
        height = 3
        properties = {
          title = "Alarms"
          alarms = [
            aws_cloudwatch_composite_alarm.degraded.arn,
            aws_cloudwatch_metric_alarm.errors.arn,
            aws_cloudwatch_metric_alarm.latency.arn,
          ]
        }
      },
    ]
  })
}
```

**6. Record every API call.** In `audit.tf`, let CloudTrail write to the bucket — only for this
trail, through the `aws:SourceArn` condition — and create a multi-Region trail. Log file
validation adds a signed **digest file** every hour, so you can prove later that no log file was
changed or deleted.

```hcl
locals {
  trail_name = "saa-orders-audit"
  # Built from its parts: referring to the trail itself would create a cycle.
  trail_arn = "arn:aws:cloudtrail:us-east-1:${local.account_id}:trail/${local.trail_name}"
}

resource "aws_s3_bucket_policy" "audit" {
  bucket = aws_s3_bucket.audit.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "CloudTrailChecksBucketAcl"
        Effect    = "Allow"
        Principal = { Service = "cloudtrail.amazonaws.com" }
        Action    = "s3:GetBucketAcl"
        Resource  = aws_s3_bucket.audit.arn
        Condition = { StringEquals = { "aws:SourceArn" = local.trail_arn } }
      },
      {
        Sid       = "CloudTrailWritesLogFiles"
        Effect    = "Allow"
        Principal = { Service = "cloudtrail.amazonaws.com" }
        Action    = "s3:PutObject"
        Resource  = "${aws_s3_bucket.audit.arn}/AWSLogs/${local.account_id}/*"
        Condition = {
          StringEquals = {
            "s3:x-amz-acl"  = "bucket-owner-full-control"
            "aws:SourceArn" = local.trail_arn
          }
        }
      },
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.audit]
}

resource "aws_cloudtrail" "audit" {
  name                          = local.trail_name
  s3_bucket_name                = aws_s3_bucket.audit.id
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true

  # CloudTrail checks the bucket policy when the trail is created.
  depends_on = [aws_s3_bucket_policy.audit]
}
```

**7.** Click **Apply** (the queue takes about half a minute), then **Run checks**. The last check
writes slow error lines to the log group and waits for the alarms. In the terminal, try a filter
pattern, watch the alarms, and see who did what:

```bash
aws logs test-metric-filter --filter-pattern '{ $.level = "ERROR" }' \
  --log-event-messages '{"level":"ERROR","latency_ms":2140}' '{"level":"INFO","latency_ms":95}'
aws cloudwatch describe-alarms --alarm-name-prefix saa-orders --alarm-types MetricAlarm CompositeAlarm \
  --query '[MetricAlarms, CompositeAlarms][].[AlarmName, StateValue]' --output table
aws cloudtrail lookup-events --max-results 5 --query 'Events[].[EventTime, EventName, Username]' --output table
```

:::note About the emulator
The emulator turns log lines into metrics and evaluates the alarms every few seconds, but it
doesn't compute percentiles — on AWS, alarm on p99 latency (`extended_statistic = "p99"`), because
an average hides the slowest requests. It doesn't run composite alarm actions either, so the last
check sends the page itself once the composite alarm is in ALARM. CloudTrail answers
`lookup-events`, but writes no log files to the bucket. On AWS, each custom metric costs $0.30 a
month and each metric alarm $0.10 (10 of each are free), a composite alarm $0.50, the first three
dashboards are free, logs cost $0.50 per GB ingested and $0.03 per GB-month stored, and the first
copy of management events in a trail is free.
:::

**Explore:**

- The security team wants a page whenever someone uses the root user. How would you get CloudTrail
  events to a place where a metric filter can count them, and what would the filter match?
- Deployments cause two minutes of errors and slow requests every afternoon. How could the
  composite alarm stay quiet during deployments without anyone turning alarms off by hand?
- An administrator in this account could stop the trail and empty the bucket. Where should the
  log files live instead, and what would stop them being deleted?
