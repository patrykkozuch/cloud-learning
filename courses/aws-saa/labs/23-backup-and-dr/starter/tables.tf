# The order service's tables.

# Orders are the business: losing them is not an option.
# TODO (step 5): turn on point-in-time recovery, and tag the table for the daily backup plan.
resource "aws_dynamodb_table" "orders" {
  name         = "saa-orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "order_id"

  attribute {
    name = "order_id"
    type = "S"
  }
}

# Sessions expire after an hour and are rebuilt when users sign in again: no backups needed.
resource "aws_dynamodb_table" "sessions" {
  name         = "saa-sessions"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "session_id"

  attribute {
    name = "session_id"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
