# The orders table, designed for its access patterns.

resource "aws_dynamodb_table" "orders" {
  name      = "saa-orders"
  hash_key  = "customer_id"
  range_key = "order_id"

  # On-demand: no capacity planning, pay per request, absorbs spikes.
  billing_mode = "PAY_PER_REQUEST"

  attribute {
    name = "customer_id"
    type = "S"
  }

  attribute {
    name = "order_id"
    type = "S"
  }

  attribute {
    name = "created_at"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  # A customer's orders by date: same partition key, another sort key.
  # Local secondary indexes can only be created together with the table.
  local_secondary_index {
    name            = "by-date"
    range_key       = "created_at"
    projection_type = "ALL"
  }

  # Orders in a status, oldest first, for the fulfilment team.
  global_secondary_index {
    name = "by-status"

    key_schema {
      attribute_name = "status"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "created_at"
      key_type       = "RANGE"
    }

    projection_type    = "INCLUDE"
    non_key_attributes = ["total"]
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = true
  }

  stream_enabled   = true
  stream_view_type = "NEW_AND_OLD_IMAGES"
}
