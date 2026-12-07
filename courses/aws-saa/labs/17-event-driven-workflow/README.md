# Orchestrate order fulfilment with EventBridge and Step Functions

The order service now publishes events to Amazon EventBridge. Build the fulfilment workflow
that starts for every new order — without writing any Lambda code.

```mermaid
flowchart LR
  svc[Order service] -->|PutEvents| bus{{saa-orders bus}}
  bus -->|"rule: OrderPlaced from saa.orders"| sm
  bus -. undeliverable .-> edlq[[saa-events-dlq]]
  subgraph sm[saa-fulfilment state machine]
    rec[RecordOrder<br/>DynamoDB PutItem] --> note[NotifyWarehouse<br/>SQS SendMessage]
    note --> done([Done])
    note -. retries exhausted .-> mark[MarkFailed<br/>DynamoDB UpdateItem] --> failed([Failed])
  end
  rec --> table[(saa-fulfilment)]
  note --> queue[[saa-warehouse]]
```

An event looks like this:

```json
{
  "source": "saa.orders",
  "detail-type": "OrderPlaced",
  "detail": { "order_id": "o-1012", "total": 99.9 }
}
```

`existing.tf` has the `saa-fulfilment` table and the `saa-warehouse` queue. Build the rest.

**Requirements**

1. A custom event bus named `saa-orders`.
2. A rule named `saa-order-placed` on that bus that matches events with source `saa.orders` and
   detail-type `OrderPlaced` — and no others.
3. A **Standard** state machine named `saa-fulfilment` that:
   - writes the order to the table with `order_id` from the event and `status` `RECEIVED`
     (DynamoDB `putItem` integration);
   - sends the event's `detail` to the warehouse queue (SQS `sendMessage` integration), retrying
     at least 3 times with exponential backoff;
   - when a step still fails, sets the order's `status` to `FAILED` (`updateItem`) and ends in a
     `Fail` state;
   - uses no Lambda functions.
4. The state machine's role allows only `dynamodb:PutItem` and `dynamodb:UpdateItem` on the
   table and `sqs:SendMessage` on the warehouse queue.
5. The rule targets the state machine with a role that may start **only** this state machine,
   and sends events it cannot deliver to a dead-letter queue named `saa-events-dlq` (whose queue
   policy lets the rule send to it).

**Apply**, then **Run checks**.

:::note About the emulator
The emulator delivers events from the bus to the state machine and runs the workflow, including
the DynamoDB and SQS integrations, so the last check exercises the whole flow. Standard
workflows on AWS cost per state transition (about 2.5 cents per 1,000), so this lab costs
fractions of a cent to run.
:::

**Explore:**

- Put an event yourself, then follow the execution:

  ```bash
  aws events put-events --entries '[{"EventBusName": "saa-orders", "Source": "saa.orders",
    "DetailType": "OrderPlaced", "Detail": "{\"order_id\": \"o-500\", \"total\": 12}"}]'
  SM=$(aws stepfunctions list-state-machines --query "stateMachines[?name=='saa-fulfilment'].stateMachineArn" --output text)
  aws stepfunctions list-executions --state-machine-arn "$SM"
  ```

- Would an **Express** workflow be cheaper here? What would you give up — and why do the exactly-once
  and execution history of Standard workflows matter for order fulfilment?
- Payment approval for orders over 1,000 needs a human. Which Step Functions pattern lets a
  workflow wait days for a callback without paying for the wait?
