# Fan out with SNS and SQS

An online shop publishes every order to an SNS topic. Billing and shipping each read orders from
their own SQS queue, so a slow shipping service never holds up billing. SNS copies each message
into every subscribed queue: this pattern is called **fan-out**.

```mermaid
flowchart LR
  shop((Shop)) -->|publish| topic[SNS topic<br/>fanout-orders]
  topic --> billing[SQS queue<br/>fanout-billing]
  topic --> shipping[SQS queue<br/>fanout-shipping]
```

A queue accepts messages from SNS only if the **queue policy** allows it, and a good policy
allows only *this* topic.

1. In `main.tf`, complete the billing queue's policy document and attach it with an
   `aws_sqs_queue_policy`.
2. Add the shipping queue: queue, policy document, queue policy and subscription.
3. In `outputs.tf`, add the `queue_urls` and `account_id` outputs.
4. **Init**, **Plan**, **Apply**, **Run checks**. One check publishes a test order and waits for
   it in both queues.

Before you apply, read the plan. Which resources does Terraform create first, and how does it
know? Then run `terraform graph` and find the edges that point to the topic.

**Explore:**

- Run `terraform console` and type `data.aws_iam_policy_document.billing.json`. This is the JSON
  that the data source built for you.
- Publish an order yourself, then read it from the billing queue:

  ```bash
  aws sns publish --topic-arn "$(terraform output -raw topic_arn)" --message '{"order_id": 1}'
  aws sqs receive-message --queue-url "$(terraform output -json queue_urls | jq -r .billing)"
  ```

- **Think:** the subscription does not reference the queue policy, so Terraform might create
  the subscription first. On real AWS, a message published in that moment would be dropped.
  Would you add `depends_on`? To which resource, and why is a comment essential?
