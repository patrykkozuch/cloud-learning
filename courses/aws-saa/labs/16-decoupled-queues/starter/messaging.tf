# Order events: the order service publishes to this topic instead of calling billing and
# shipping directly. Connect the consumers' queues to it.

locals {
  consumers = toset(["billing", "shipping"])
}

resource "aws_sns_topic" "orders" {
  name = "saa-order-events"
}

# TODO (step 1): a dead-letter queue per consumer, named saa-<consumer>-dlq.

resource "aws_sqs_queue" "work" {
  for_each = local.consumers

  name = "saa-${each.key}"

  # TODO (step 2): visibility timeout, long polling and a redrive policy.
}

# TODO (step 3): a queue policy that lets only the order events topic send to the queues.
# TODO (step 4): subscribe the billing queue to the topic.
# TODO (step 5): subscribe the shipping queue, for order_placed events only.
