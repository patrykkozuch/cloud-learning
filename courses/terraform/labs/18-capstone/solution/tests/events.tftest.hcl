# Unit tests for modules/events, with a mocked provider: no AWS calls, no cost.
# Every run only plans: an apply would run the announcement's local-exec provisioner, and
# provisioners run even when the provider is mocked.
mock_provider "aws" {}

variables {
  name        = "orders"
  environment = "staging"
  release     = "1.0.0"
}

run "staging_keeps_messages_for_a_day" {
  command = plan

  module {
    source = "./modules/events"
  }

  assert {
    condition     = aws_sqs_queue.this.message_retention_seconds == 86400
    error_message = "Staging should keep messages for one day."
  }

  assert {
    condition     = aws_sqs_queue.this.name == "orders-staging"
    error_message = "The queue should be named <name>-<environment>."
  }
}

run "prod_keeps_messages_for_a_week" {
  command = plan

  module {
    source = "./modules/events"
  }

  variables {
    environment = "prod"
  }

  assert {
    condition     = aws_sqs_queue.this.message_retention_seconds == 604800
    error_message = "Production should keep messages for seven days."
  }
}

run "failed_messages_go_to_the_dlq" {
  command = plan

  module {
    source = "./modules/events"
  }

  # ARNs are unknown until apply. Give the DLQ one during the plan, so the redrive policy is known.
  override_resource {
    target          = aws_sqs_queue.dlq
    override_during = plan
    values = {
      arn = "arn:aws:sqs:us-east-1:111111111111:orders-staging-dlq"
    }
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.this.redrive_policy).deadLetterTargetArn == "arn:aws:sqs:us-east-1:111111111111:orders-staging-dlq"
    error_message = "The queue's redrive policy should point at its dead-letter queue."
  }
}

run "rejects_unknown_environments" {
  command = plan

  module {
    source = "./modules/events"
  }

  variables {
    environment = "qa"
  }

  expect_failures = [var.environment]
}
