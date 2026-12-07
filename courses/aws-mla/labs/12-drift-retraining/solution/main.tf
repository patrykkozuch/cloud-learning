# Monitoring for the churn endpoint: captured traffic and reports in S3, CloudWatch alarms on the
# metrics that monitor.py publishes, and an EventBridge rule that turns drift reports into
# retraining requests.

locals {
  endpoint  = "churn-endpoint"
  namespace = "MLModels/Churn"
}

resource "aws_s3_bucket" "monitoring" {
  bucket        = "churn-monitoring"
  force_destroy = true
}

# Captured requests contain customer data: keep them only as long as monitoring needs them.
resource "aws_s3_bucket_lifecycle_configuration" "monitoring" {
  bucket = aws_s3_bucket.monitoring.id

  rule {
    id     = "expire-captured-data"
    status = "Enabled"

    filter {
      prefix = "datacapture/"
    }

    expiration {
      days = 90
    }
  }
}

# The baselining job's output: bin edges and shares of the training data, and the constraints.
resource "aws_s3_object" "baseline" {
  bucket       = aws_s3_bucket.monitoring.id
  key          = "baseline/baseline.json"
  source       = "${path.module}/baseline.json"
  etag         = filemd5("${path.module}/baseline.json")
  content_type = "application/json"
}

resource "aws_sns_topic" "ml_alerts" {
  name = "ml-team-alerts"
}

# Broken inputs need people, not retraining: alarm on any data quality violation.
resource "aws_cloudwatch_metric_alarm" "data_quality" {
  alarm_name          = "churn-data-quality"
  alarm_description   = "The daily monitoring job found data quality violations in requests to the churn endpoint."
  namespace           = local.namespace
  metric_name         = "DataQualityViolations"
  dimensions          = { Endpoint = local.endpoint }
  statistic           = "Maximum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ml_alerts.arn]
}

# One day above the threshold can be noise, such as a holiday or a batch of test traffic. The
# alarm needs MaxPSI above 0.2 on 2 of the last 3 daily runs.
resource "aws_cloudwatch_metric_alarm" "drift" {
  alarm_name          = "churn-feature-drift"
  alarm_description   = "Requests to the churn endpoint drifted from the training data (PSI above 0.2) on 2 of the last 3 days."
  namespace           = local.namespace
  metric_name         = "MaxPSI"
  dimensions          = { Endpoint = local.endpoint }
  statistic           = "Maximum"
  period              = 86400
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 0.2
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ml_alerts.arn]
}

resource "aws_sqs_queue" "retraining" {
  name                    = "churn-retraining-requests"
  sqs_managed_sse_enabled = true
}

# monitor.py sends a "Data drift report" event every day. Only reports with a max_psi above 0.2
# and no data quality violations start retraining: retraining on broken inputs would teach the
# model the bug.
resource "aws_cloudwatch_event_rule" "retrain" {
  name        = "churn-drift-retrain"
  description = "Queue a retraining request when the churn endpoint's inputs drift and the data is valid."
  event_pattern = jsonencode({
    source        = ["ml.monitoring"]
    "detail-type" = ["Data drift report"]
    detail = {
      endpoint                = [local.endpoint]
      max_psi                 = [{ numeric = [">", 0.2] }]
      data_quality_violations = [0]
    }
  })
}

resource "aws_cloudwatch_event_target" "retrain" {
  rule      = aws_cloudwatch_event_rule.retrain.name
  target_id = "retraining-queue"
  arn       = aws_sqs_queue.retraining.arn
}

# EventBridge delivers to SQS with the permission in the queue's resource policy, not with a role.
resource "aws_sqs_queue_policy" "retraining" {
  queue_url = aws_sqs_queue.retraining.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowRetrainRule"
      Effect    = "Allow"
      Principal = { Service = "events.amazonaws.com" }
      Action    = "sqs:SendMessage"
      Resource  = aws_sqs_queue.retraining.arn
      Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.retrain.arn } }
    }]
  })
}

output "retraining_queue_url" {
  value = aws_sqs_queue.retraining.id
}
