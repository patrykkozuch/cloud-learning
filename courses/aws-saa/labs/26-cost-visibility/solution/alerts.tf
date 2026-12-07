# One topic for every cost alert. AWS Budgets and Cost Anomaly Detection publish as services,
# so the topic policy must allow them — for this account only.
resource "aws_sns_topic" "cost_alerts" {
  name = "saa-cost-alerts"
}

resource "aws_sns_topic_policy" "cost_alerts" {
  arn = aws_sns_topic.cost_alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "BudgetsPublish"
        Effect    = "Allow"
        Principal = { Service = "budgets.amazonaws.com" }
        Action    = "SNS:Publish"
        Resource  = aws_sns_topic.cost_alerts.arn
        Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
      },
      {
        Sid       = "CostAnomalyDetectionPublish"
        Effect    = "Allow"
        Principal = { Service = "costalerts.amazonaws.com" }
        Action    = "SNS:Publish"
        Resource  = aws_sns_topic.cost_alerts.arn
        Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
      },
    ]
  })
}

# The orders team's monthly budget, for costs tagged CostCenter = orders.
resource "aws_budgets_budget" "orders" {
  name         = "saa-orders-monthly"
  budget_type  = "COST"
  limit_amount = "2000"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "TagKeyValue"
    values = ["user:CostCenter$orders"]
  }

  # Early warning: the month is on course to pass 80% of the budget.
  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = 80
    threshold_type            = "PERCENTAGE"
    notification_type         = "FORECASTED"
    subscriber_sns_topic_arns = [aws_sns_topic.cost_alerts.arn]
  }

  # The budget is spent.
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_sns_topic_arns  = [aws_sns_topic.cost_alerts.arn]
    subscriber_email_addresses = ["finops@example.com"]
  }

  depends_on = [aws_sns_topic_policy.cost_alerts]
}

# At 120% of the budget, stop developers from launching large instances, without waiting for a
# person to approve it.
resource "aws_budgets_budget_action" "guardrail" {
  budget_name        = aws_budgets_budget.orders.name
  action_type        = "APPLY_IAM_POLICY"
  approval_model     = "AUTOMATIC"
  notification_type  = "ACTUAL"
  execution_role_arn = aws_iam_role.budgets_actions.arn

  action_threshold {
    action_threshold_type  = "PERCENTAGE"
    action_threshold_value = 120
  }

  definition {
    iam_action_definition {
      policy_arn = aws_iam_policy.deny_expensive_launches.arn
      roles      = [aws_iam_role.developers.name]
    }
  }

  subscriber {
    subscription_type = "SNS"
    address           = aws_sns_topic.cost_alerts.arn
  }
}

# Machine learning watches each service's spend and flags unusual changes.
resource "aws_ce_anomaly_monitor" "services" {
  name              = "saa-services"
  monitor_type      = "DIMENSIONAL"
  monitor_dimension = "SERVICE"
}

# Alert at once, but only for anomalies that matter: at least $100 and at least 20% above
# the expected spend.
resource "aws_ce_anomaly_subscription" "immediate" {
  name             = "saa-cost-anomalies"
  frequency        = "IMMEDIATE"
  monitor_arn_list = [aws_ce_anomaly_monitor.services.arn]

  subscriber {
    type    = "SNS"
    address = aws_sns_topic.cost_alerts.arn
  }

  threshold_expression {
    and {
      dimension {
        key           = "ANOMALY_TOTAL_IMPACT_ABSOLUTE"
        match_options = ["GREATER_THAN_OR_EQUAL"]
        values        = ["100"]
      }
    }

    and {
      dimension {
        key           = "ANOMALY_TOTAL_IMPACT_PERCENTAGE"
        match_options = ["GREATER_THAN_OR_EQUAL"]
        values        = ["20"]
      }
    }
  }

  depends_on = [aws_sns_topic_policy.cost_alerts]
}
