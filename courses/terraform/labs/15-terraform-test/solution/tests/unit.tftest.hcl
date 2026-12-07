# Unit tests: the AWS provider is mocked, so there are no credentials, no API calls and no cost.
mock_provider "aws" {}

variables {
  name = "unit-orders"
}

run "dlq_by_default" {
  command = plan

  assert {
    condition     = length(aws_sqs_queue.dlq) == 1
    error_message = "A dead-letter queue should be created by default."
  }

  assert {
    condition     = aws_sqs_queue.dlq[0].name == "unit-orders-dlq"
    error_message = "The dead-letter queue should be named <name>-dlq, not ${aws_sqs_queue.dlq[0].name}."
  }
}

run "no_dlq_when_disabled" {
  command = plan

  variables {
    dead_letter = false
  }

  assert {
    condition     = length(aws_sqs_queue.dlq) == 0
    error_message = "No dead-letter queue should be created when dead_letter is false."
  }

  assert {
    condition     = output.dlq_arn == null
    error_message = "dlq_arn should be null when there is no dead-letter queue."
  }
}

# A mocked apply: values only AWS knows, such as ARNs, are invented by the mock provider.
run "redrive_points_at_dlq" {
  variables {
    max_receive_count = 3
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.this.redrive_policy).deadLetterTargetArn == aws_sqs_queue.dlq[0].arn
    error_message = "The redrive policy should point at the dead-letter queue."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.this.redrive_policy).maxReceiveCount == 3
    error_message = "maxReceiveCount should come from var.max_receive_count."
  }
}

run "rejects_bad_names" {
  command = plan

  variables {
    name = "Orders_Queue"
  }

  expect_failures = [var.name]
}

run "rejects_too_many_receives" {
  command = plan

  variables {
    max_receive_count = 50
  }

  expect_failures = [var.max_receive_count]
}
