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

  # TODO: a second assert: the real queue's redrive policy points at output.dlq_arn
}
