# Decouple order processing with SNS and SQS

When a customer places an order, the order service calls the billing and shipping services
directly. When shipping is slow, checkout is slow; when shipping is down, orders fail. You will
decouple them: the order service publishes **one event** to an SNS topic, and each consumer
reads from **its own SQS queue**.

```mermaid
flowchart LR
  orders[Order service] -->|publish| topic((saa-order-events))
  topic -->|all events| billing[[saa-billing]]
  topic -->|"event_type = order_placed"| shipping[[saa-shipping]]
  billing -. after 5 failures .-> bdlq[[saa-billing-dlq]]
  shipping -. after 5 failures .-> sdlq[[saa-shipping-dlq]]
  billing --> bw[Billing workers]
  shipping --> sw[Shipping workers]
```

Each event carries a message attribute `event_type` — `order_placed` or `order_cancelled`.
Billing handles both; shipping only ships new orders. A worker can take up to **90 seconds** to
process a message.

`messaging.tf` has the topic and the two work queues, created with `for_each` over
`local.consumers`.

1. **Dead-letter queues.** Add `aws_sqs_queue.dlq` with the same `for_each`, named
   `"saa-${each.key}-dlq"`, keeping messages for the maximum 14 days
   (`message_retention_seconds = 1209600`).
2. **Tune the work queues.** In `aws_sqs_queue.work`, add:

   ```hcl
   visibility_timeout_seconds = 120 # longer than the slowest message takes
   receive_wait_time_seconds  = 20  # long polling

   redrive_policy = jsonencode({
     deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
     maxReceiveCount     = 5
   })
   ```

3. **Let the topic in.** SNS needs permission to send to each queue. Add a policy document and a
   queue policy:

   ```hcl
   data "aws_iam_policy_document" "from_topic" {
     for_each = local.consumers

     statement {
       actions   = ["sqs:SendMessage"]
       resources = [aws_sqs_queue.work[each.key].arn]

       principals {
         type        = "Service"
         identifiers = ["sns.amazonaws.com"]
       }

       condition {
         test     = "ArnEquals"
         variable = "aws:SourceArn"
         values   = [aws_sns_topic.orders.arn]
       }
     }
   }

   resource "aws_sqs_queue_policy" "work" {
     for_each  = local.consumers
     queue_url = aws_sqs_queue.work[each.key].id
     policy    = data.aws_iam_policy_document.from_topic[each.key].json
   }
   ```

4. **Subscribe billing.** Add an `aws_sns_topic_subscription` with `protocol = "sqs"`, the
   billing queue's ARN as `endpoint`, and `raw_message_delivery = true` so the queue receives the
   event itself rather than an SNS envelope.
5. **Subscribe shipping** the same way, with a filter:

   ```hcl
   filter_policy = jsonencode({
     event_type = ["order_placed"]
   })
   ```

6. **Apply**, then **Run checks**.

:::note About the emulator
The emulator delivers SNS messages to SQS, applies filter policies and moves messages to
dead-letter queues, so the experiments below behave as on AWS. It does not enforce the queue
policy — on AWS, a missing or wrong policy silently drops deliveries, which makes this mistake
hard to spot.
:::

**Explore:**

- Publish an event and read it back:

  ```bash
  TOPIC=$(aws sns list-topics --query "Topics[?ends_with(TopicArn, ':saa-order-events')].TopicArn" --output text)
  aws sns publish --topic-arn "$TOPIC" --message '{"order_id": "o-1"}' \
    --message-attributes '{"event_type": {"DataType": "String", "StringValue": "order_placed"}}'
  aws sqs receive-message --queue-url "$(aws sqs get-queue-url --queue-name saa-shipping --query QueueUrl --output text)"
  ```

  How long did `receive-message` wait when the queue was empty, and why?
- Simulate a poison message: send one to `saa-shipping` and receive it six times with
  `--visibility-timeout 0` without deleting it. Where is it now?
- A payment service must process events for each order **in order**, exactly once. Which SNS and
  SQS features would you use instead of these standard queues?
