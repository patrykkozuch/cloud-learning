# Unit tests: the AWS provider is mocked, so there are no credentials, no API calls and no cost.
mock_provider "aws" {}

variables {
  name = "unit-orders"
}

# An example: a plan-only run with two assertions.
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

# TODO: run "no_dlq_when_disabled" (a plan): with dead_letter = false, there is no DLQ and the
#       dlq_arn output is null.

# TODO: run "redrive_points_at_dlq": with max_receive_count = 3, the redrive policy points at the
#       DLQ's ARN and has maxReceiveCount 3. ARNs are only known after apply, so leave out
#       `command = plan`: with the mock provider an apply creates nothing real.
#       Hint: jsondecode(aws_sqs_queue.this.redrive_policy).deadLetterTargetArn

# TODO: run "rejects_bad_names": a name such as "Orders_Queue" must fail the validation of
#       var.name (expect_failures).

# TODO: run "rejects_too_many_receives": max_receive_count = 50 must fail its validation.
