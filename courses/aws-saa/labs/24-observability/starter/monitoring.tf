resource "aws_cloudwatch_log_group" "api" {
  name = "/saa/orders-api"
  # TODO (step 1): keep the logs for 30 days instead of forever.
}

# TODO (step 1): two metric filters that turn log lines into the Errors and Latency metrics.

# TODO (step 2): the alerts topic, its subscription to the on-call queue, and the queue policy.

# TODO (step 3): one alarm for errors and one for latency.

# TODO (step 4): the composite alarm that pages on-call.

# TODO (step 5): the dashboard.
