# Cost controls for the support assistant: an application inference profile that carries the
# app's cost allocation tags, an alarm on the usage metrics that assistant.py publishes, and a
# budget on the tagged spend.

locals {
  application = "support-assistant"
}

# The US cross-Region (geographic) inference profile for Amazon Nova Lite, which AWS manages.
data "aws_bedrock_inference_profile" "nova_lite_us" {
  inference_profile_id = "us.amazon.nova-lite-v1:0"
}

# TODO 1: the application calls this profile, so its usage carries the profile's tags. Copy
# the US cross-Region profile above instead of one Region's model, so that requests can use
# spare capacity in other US Regions, and tag the profile with team = "support" and
# app = local.application.
resource "aws_bedrock_inference_profile" "support" {
  name        = local.application
  description = "Support assistant on Amazon Nova Lite routed across US Regions"

  model_source {
    copy_from = "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-lite-v1:0"
  }
}

resource "aws_sns_topic" "cost_alerts" {
  name = "genai-cost-alerts"
}

# AWS Budgets publishes to the topic as its service principal.
resource "aws_sns_topic_policy" "cost_alerts" {
  arn = aws_sns_topic.cost_alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowBudgets"
      Effect    = "Allow"
      Principal = { Service = "budgets.amazonaws.com" }
      Action    = "SNS:Publish"
      Resource  = aws_sns_topic.cost_alerts.arn
    }]
  })
}

# assistant.py publishes EstimatedCost after each run. More than $5 in an hour is far outside
# normal use: a loop, a leaked key or a prompt that grew by accident.
resource "aws_cloudwatch_metric_alarm" "hourly_cost" {
  alarm_name          = "support-assistant-hourly-cost"
  alarm_description   = "The support assistant's estimated model cost was above $5 in one hour."
  namespace           = "GenAI/Usage"
  metric_name         = "EstimatedCost"
  dimensions          = { Application = local.application }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.cost_alerts.arn]
}

# TODO 2: this budget counts the spend of the whole account, and only speaks up once the money
# is spent. Count only spend tagged app = support-assistant (a cost_filter named TagKeyValue
# with the value "user:app$support-assistant"), and notify the topic when the ACTUAL spend
# passes 80% and when the FORECASTED spend passes 100% of the limit.
resource "aws_budgets_budget" "support" {
  name         = "genai-support-assistant"
  budget_type  = "COST"
  limit_amount = "300"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = 100
    threshold_type            = "PERCENTAGE"
    notification_type         = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.cost_alerts.arn]
  }
}

output "profile_arn" {
  value = aws_bedrock_inference_profile.support.arn
}
