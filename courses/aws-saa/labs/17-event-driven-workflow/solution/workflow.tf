# Fulfilment: record the order, ask the warehouse to pick it, and record a failure if a step
# keeps failing. Step Functions calls DynamoDB and SQS directly — no Lambda code to maintain.

resource "aws_sfn_state_machine" "fulfilment" {
  name     = "saa-fulfilment"
  type     = "STANDARD"
  role_arn = aws_iam_role.workflow.arn

  definition = jsonencode({
    Comment = "Fulfil an OrderPlaced event"
    StartAt = "RecordOrder"
    States = {
      RecordOrder = {
        Type     = "Task"
        Resource = "arn:aws:states:::dynamodb:putItem"
        Parameters = {
          TableName = aws_dynamodb_table.fulfilment.name
          Item = {
            order_id = { "S.$" = "$.detail.order_id" }
            status   = { S = "RECEIVED" }
          }
        }
        ResultPath = null
        Retry = [{
          ErrorEquals     = ["States.ALL"]
          IntervalSeconds = 2
          MaxAttempts     = 3
          BackoffRate     = 2
        }]
        Catch = [{
          ErrorEquals = ["States.ALL"]
          ResultPath  = "$.error"
          Next        = "Failed"
        }]
        Next = "NotifyWarehouse"
      }

      NotifyWarehouse = {
        Type     = "Task"
        Resource = "arn:aws:states:::sqs:sendMessage"
        Parameters = {
          QueueUrl        = aws_sqs_queue.warehouse.url
          "MessageBody.$" = "States.JsonToString($.detail)"
        }
        ResultPath = null
        Retry = [{
          ErrorEquals     = ["States.ALL"]
          IntervalSeconds = 2
          MaxAttempts     = 3
          BackoffRate     = 2
        }]
        Catch = [{
          ErrorEquals = ["States.ALL"]
          ResultPath  = "$.error"
          Next        = "MarkFailed"
        }]
        Next = "Done"
      }

      MarkFailed = {
        Type     = "Task"
        Resource = "arn:aws:states:::dynamodb:updateItem"
        Parameters = {
          TableName                 = aws_dynamodb_table.fulfilment.name
          Key                       = { order_id = { "S.$" = "$.detail.order_id" } }
          UpdateExpression          = "SET #s = :failed"
          ExpressionAttributeNames  = { "#s" = "status" }
          ExpressionAttributeValues = { ":failed" = { S = "FAILED" } }
        }
        ResultPath = null
        Next       = "Failed"
      }

      Failed = {
        Type  = "Fail"
        Error = "FulfilmentFailed"
        Cause = "A fulfilment step failed after its retries"
      }

      Done = {
        Type = "Succeed"
      }
    }
  })
}
