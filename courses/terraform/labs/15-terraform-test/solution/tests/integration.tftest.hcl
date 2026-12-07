# Integration test: real queues, in the emulator. terraform test creates them, runs the
# assertions and destroys them again.

variables {
  name = "tftest-orders"
}

run "creates_queue_with_dlq" {
  assert {
    condition     = startswith(output.dlq_arn, "arn:aws:sqs:")
    error_message = "The dead-letter queue should exist, but dlq_arn is ${coalesce(output.dlq_arn, "null")}."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.this.redrive_policy).deadLetterTargetArn == output.dlq_arn
    error_message = "The queue's redrive policy should point at the dead-letter queue."
  }
}
