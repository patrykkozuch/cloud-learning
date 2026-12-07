# The orders table as the first version of the service created it. It answers one question —
# "get order X of customer Y" — and nothing else. Redesign it for the access patterns in the
# README.

resource "aws_dynamodb_table" "orders" {
  name      = "saa-orders"
  hash_key  = "customer_id"
  range_key = "order_id"

  # TODO (step 1): traffic is spiky and unpredictable — stop provisioning capacity.
  billing_mode   = "PROVISIONED"
  read_capacity  = 5
  write_capacity = 5

  attribute {
    name = "customer_id"
    type = "S"
  }

  attribute {
    name = "order_id"
    type = "S"
  }

  # TODO (step 2): a customer's orders by date — a local secondary index named by-date.
  # TODO (step 3): orders in a status, oldest first — a global secondary index named by-status.
  # TODO (step 4): expire abandoned carts automatically with TTL on the expires_at attribute.
  # TODO (step 5): continuous backups with point-in-time recovery.
  # TODO (step 6): a stream with old and new images for the order events consumer.
}
