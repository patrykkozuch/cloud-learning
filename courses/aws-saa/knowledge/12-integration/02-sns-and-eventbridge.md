---
title: Fan-out and events with SNS and EventBridge
minutes: 25
objectives:
  - Fan out one message to many consumers with SNS and SQS
  - Filter messages per subscriber, and choose FIFO topics when order matters
  - Route events between services, accounts and SaaS applications with EventBridge rules, Pipes and Scheduler
  - Choose between SQS, SNS, EventBridge and Amazon MQ
key_points:
  - SNS pushes each message to every subscription — SQS, Lambda, HTTP/S, email, SMS, mobile push, Firehose
  - SNS + SQS fan-out gives each consumer its own durable queue; filter policies send each only what it needs
  - EventBridge routes events from AWS services, your applications and SaaS partners with content-based rules
  - EventBridge Scheduler runs one-time and recurring schedules; Pipes connect a source to a target with filtering and enrichment
  - Amazon MQ runs ActiveMQ and RabbitMQ for applications that already use JMS, AMQP, MQTT or STOMP
pretest: [sns-fanout, eb-saas-events]
labs: [decoupled-queues, event-driven-workflow]
---

## Amazon SNS: publish once, deliver to many

An **SNS topic** pushes each published message to all its **subscriptions**: SQS queues, Lambda
functions, HTTP/S endpoints, Data Firehose streams, email, SMS and mobile push.

The classic pattern is **fan-out**: one topic, one SQS queue per consuming service. Every service
gets its own copy in its own durable queue, scales on its own, and can be offline without
affecting the others. Adding a consumer means adding a subscription — the publisher doesn't change.

- **Filter policies** on a subscription deliver only matching messages — by message attributes or
  by the message body.
- **Raw message delivery** sends the message itself to SQS and HTTP endpoints, without the SNS
  JSON envelope.
- **FIFO topics** keep order per message group and deduplicate, delivering to SQS FIFO queues.
- The receiving queue needs a **queue policy** that allows `sns.amazonaws.com` to send, scoped
  with `aws:SourceArn` to the topic.
- Messages up to **1 MiB** (for SQS, Lambda and Firehose subscriptions); failed deliveries are
  retried and can go to a subscription **dead-letter queue**.

```mermaid
flowchart LR
  p[Publisher] --> t((SNS topic))
  t --> q1[[Queue: billing]] --> c1[Billing]
  t -->|filter| q2[[Queue: shipping]] --> c2[Shipping]
  t --> l[Lambda: analytics]
```

```question
id: sns-filter-policy
prompt: >-
  An SNS topic publishes all order events. A new fraud service only needs events for orders over
  $1,000, and the team wants to avoid writing filtering code. What should they do?
choices:
  - text: Subscribe the fraud service's SQS queue to the topic with a filter policy on the order amount
    correct: true
  - text: Create a second topic and have the publisher send large orders to both
    why: Changes the publisher for every new consumer need.
  - text: Subscribe the queue without a filter and discard small orders in the service
    why: Works, but it is the filtering code the team wanted to avoid, and it pays for unneeded messages.
  - text: Use an SQS delay queue
    why: Delays messages; it does not filter them.
explanation: Filter policies match message attributes or body content, so each subscriber receives only what it needs.
```

## Amazon EventBridge: routing events

**EventBridge** is a serverless **event bus**. Events are JSON documents with a `source`,
`detail-type` and `detail`. **Rules** match events by content (**event patterns**) and send them
to **targets** — Lambda, Step Functions, SQS, SNS, Kinesis, API destinations (any HTTP API),
another event bus and many more.

- The **default bus** receives events from AWS services — an EC2 instance changed state, an S3
  object was created, a CodePipeline stage failed.
- **Custom buses** carry your applications' events; **partner buses** receive events from SaaS
  providers such as Zendesk, Datadog or Shopify.
- Rules can send events to buses in **other accounts and Regions** for central processing.
- **Archive and replay** keep events and replay them — to recover or test a new consumer.
- Targets have **retry policies** and **dead-letter queues** for events that cannot be delivered.
- **EventBridge Scheduler** runs millions of one-time or recurring schedules (cron or rate, with
  time zones) that call AWS APIs directly. It replaces scheduled rules for new work.
- **EventBridge Pipes** connect one source (SQS, Kinesis, DynamoDB Streams, MSK, MQ) to one target,
  with filtering, an optional enrichment step and transformation — integration without glue code.

```card
id: c-sns-vs-eventbridge
front: SNS or EventBridge?
back: SNS — high-throughput push to many subscribers, mobile and SMS, simple attribute or body filters. EventBridge — content-based routing of events from AWS services, your apps and SaaS partners, cross-account buses, archive and replay, schemas, Scheduler and Pipes.
```

## Choosing a messaging service

| Need | Service |
|---|---|
| Buffer work for one consumer group; pull-based; retries | **SQS** |
| Push one message to many subscribers, including mobile, SMS and email | **SNS** (+ SQS for fan-out) |
| React to AWS service events, SaaS events, rich routing rules | **EventBridge** |
| Run jobs on a schedule | **EventBridge Scheduler** |
| Existing app uses JMS, AMQP, MQTT, STOMP or OpenWire with ActiveMQ or RabbitMQ | **Amazon MQ** |
| Real-time streams with replay and multiple readers at high volume | **Kinesis Data Streams** or **MSK** (analytics module) |

:::exam
"Migrate an on-premises app that uses an ActiveMQ/RabbitMQ broker without code changes" →
**Amazon MQ** (Multi-AZ active/standby). "Process events from a SaaS application" or "react when an
EC2 instance stops" → **EventBridge**. "Send the same message to several queues" → **SNS fan-out**.
"Run a task every night at 02:00 in Paris time" → **EventBridge Scheduler**.
:::

```question
id: eb-ec2-state
prompt: >-
  Operations wants a Lambda function to run whenever any EC2 instance in the account enters the
  stopped state. What is the simplest way to trigger it?
choices:
  - text: An EventBridge rule on the default event bus matching EC2 instance state-change events with state stopped, targeting the function
    correct: true
  - text: A CloudWatch alarm on CPU utilization dropping to zero
    why: Indirect and unreliable; a stopped instance reports no metrics.
  - text: A Lambda function that calls DescribeInstances every minute
    why: Polling adds cost and delay.
  - text: An SNS topic subscribed to the EC2 service
    why: EC2 does not publish state changes to SNS topics you subscribe to directly.
explanation: AWS services emit events to the default bus; a rule with a pattern routes them to targets.
```

```reflect
prompt: A team publishes OrderPlaced events and wants three new consumers next quarter — one in another AWS account. Would you choose SNS with SQS fan-out or EventBridge, and why?
answer: >-
  Either works. EventBridge fits well: consumers add their own rules without touching the
  publisher, content-based patterns filter on any field, a rule can forward to a bus in the other
  account, and archive and replay help new consumers backfill. SNS with SQS fan-out fits when
  throughput is very high or each consumer needs a durable queue with its own retry and DLQ
  handling — and EventBridge can still target SQS queues to get those benefits.
```
