resource "aws_cloudwatch_log_group" "api" {
  name              = "/saa/orders-api"
  retention_in_days = 30
}

# Step 1: turn log lines into metrics.

# One per error line. The default value records a 0 for minutes with logs but no errors.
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

# The latency of every request. No default value: zeros would pull the average down.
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

# Step 2: a topic that pages the on-call team.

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

# Step 3: one alarm per signal. They have no actions: they show up on the dashboard, and the
# composite alarm decides when to page.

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

# Step 4: page only when customers are affected.

resource "aws_cloudwatch_composite_alarm" "degraded" {
  alarm_name        = "saa-orders-degraded"
  alarm_description = "Customers are affected: errors and slow responses at the same time"
  alarm_rule        = "ALARM(${aws_cloudwatch_metric_alarm.errors.alarm_name}) AND ALARM(${aws_cloudwatch_metric_alarm.latency.alarm_name})"
  alarm_actions     = [aws_sns_topic.alerts.arn]
  ok_actions        = [aws_sns_topic.alerts.arn]
}

# Step 5: the service at a glance.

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
