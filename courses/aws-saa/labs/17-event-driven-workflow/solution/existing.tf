# Already in place: the fulfilment table that tracks each order's status, and the queue the
# warehouse system reads picking requests from.

resource "aws_dynamodb_table" "fulfilment" {
  name         = "saa-fulfilment"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "order_id"

  attribute {
    name = "order_id"
    type = "S"
  }
}

resource "aws_sqs_queue" "warehouse" {
  name                      = "saa-warehouse"
  receive_wait_time_seconds = 20
}
