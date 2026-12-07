---
title: Decoupling with Amazon SQS
minutes: 25
objectives:
  - Explain how a queue decouples producers from consumers and absorbs load spikes
  - Configure visibility timeout, long polling, delay and retention for a workload
  - Choose between standard and FIFO queues
  - Isolate failing messages with dead-letter queues and scale consumers on queue depth
key_points:
  - A queue lets producers and consumers fail, scale and deploy independently — the core of loose coupling
  - Visibility timeout hides a received message while it is processed; set it longer than the processing time
  - Long polling (up to 20 seconds) cuts empty receives and cost
  - Standard queues — nearly unlimited throughput, at-least-once, best-effort order; FIFO — ordered per message group, exactly-once processing
  - Dead-letter queues collect messages that fail repeatedly; Auto Scaling on backlog per instance sizes the consumer fleet
pretest: [sqs-spike-buffer, sqs-visibility]
labs: [decoupled-queues]
---

In a **tightly coupled** design, a web tier calls a processing tier directly. If processing is
slow or down, requests fail; a traffic spike hits every tier at once. Put an **Amazon SQS queue**
between them and the producer just enqueues work and moves on. Consumers process messages at
their own pace, scale on the backlog, and can be down for a while without losing anything.

## How a message flows

1. A producer **sends** a message (up to **1 MiB**; larger payloads go to S3 with a pointer —
   the SQS Extended Client Library does this for you).
2. A consumer **receives** it. The message stays in the queue but is hidden for the **visibility
   timeout** (default 30 seconds, up to 12 hours).
3. The consumer processes it and **deletes** it. If the consumer crashes, the timeout expires and
   another consumer receives the message again.

Settings that matter:

| Setting | Range | Why it matters |
|---|---|---|
| Visibility timeout | 0 s – 12 h | Too short → duplicate processing; too long → slow retries after a crash. A consumer can extend it for one message. |
| Receive wait time | 0 – 20 s | 20 s = **long polling**: fewer empty, billed receives and faster delivery |
| Message retention | 1 min – 14 days (default 4 days) | How long unprocessed messages survive a consumer outage |
| Delivery delay | 0 – 15 min | Postpone processing of new messages (delay queue) |

```question
id: sqs-visibility-duplicates
prompt: >-
  Consumers of an SQS queue take about 60 seconds to process each message. The team notices that
  many messages are processed twice. The queue uses the default settings. What is the MOST likely
  fix?
choices:
  - text: Increase the queue's visibility timeout above the processing time, for example to 90 seconds
    correct: true
  - text: Enable long polling
    why: Long polling reduces empty receives; it does not stop messages reappearing.
  - text: Switch to a FIFO queue
    why: Would not change the 30-second visibility timeout that causes the duplicates.
  - text: Add a dead-letter queue
    why: Catches messages that fail repeatedly; these messages succeed, just twice.
explanation: With a 30-second visibility timeout, messages become visible again while still being processed.
```

## Standard or FIFO

| | Standard | FIFO (name ends in `.fifo`) |
|---|---|---|
| Throughput | Nearly unlimited | 300 API calls per second per action, 3,000 messages with batching — far more with high-throughput mode |
| Delivery | At least once — occasional duplicates | Exactly-once processing (deduplication within 5 minutes) |
| Order | Best effort | Strict order **within a message group ID** |

Use FIFO when order or duplicates matter — financial transactions, commands to one device,
inventory updates for one item. Use a different message group ID per entity (order, account) so
that groups are processed in parallel while each stays ordered.

## Failures and scaling

- **Dead-letter queue (DLQ)**: after **maxReceiveCount** failed receives, SQS moves a message to
  the DLQ so a **poison message** does not block or loop forever. Alarm on DLQ depth, fix the
  cause, then **redrive** the messages back to the source queue. A FIFO queue needs a FIFO DLQ.
- **Scaling consumers**: an Auto Scaling group can track **backlog per instance**
  (`ApproximateNumberOfMessagesVisible` ÷ running instances) against how many messages one instance
  can handle within the acceptable latency. Lambda scales its pollers automatically for SQS event
  sources.
- **Security**: encryption at rest (SSE-SQS by default, or SSE-KMS), queue policies for
  cross-account and service access, and VPC interface endpoints.

:::exam
"Decouple", "absorb spikes", "process asynchronously", "orders must not be lost if the
processing tier fails" → **SQS between the tiers**. "Processed twice" → visibility timeout. "In
order" or "exactly once" → **FIFO** (with message group IDs). "Messages that keep failing" →
**DLQ**. "Many empty responses / reduce cost of polling" → **long polling**. "Scale workers on
queue length" → **target tracking on backlog per instance**.
:::

```card
id: c-sqs-fifo
front: What do SQS FIFO queues guarantee, and at what cost?
back: Strict ordering within a message group ID and exactly-once processing (5-minute deduplication window). Throughput is limited — 300 calls per second per action, 3,000 messages with batching — unless high-throughput mode is on.
```

```question
id: sqs-scale-backlog
prompt: >-
  Video encoding jobs arrive in an SQS queue at unpredictable rates. Each EC2 worker in an Auto
  Scaling group can encode 10 jobs per minute, and jobs should start within 5 minutes. Which
  scaling approach keeps latency in bounds at the lowest cost?
choices:
  - text: Target tracking on a custom metric of backlog per instance, with a target of 50 messages
    correct: true
  - text: Target tracking on average CPU utilization at 50%
    why: CPU does not reflect how many jobs are waiting.
  - text: A scheduled action that doubles capacity every morning
    why: Arrivals are unpredictable.
  - text: A fixed fleet sized for the largest spike ever seen
    why: Pays for idle workers most of the time.
explanation: Ten jobs per minute for five minutes is 50 messages per instance; scaling on backlog per instance keeps waiting time bounded.
```

```reflect
prompt: An architect proposes replacing the synchronous call from the web tier to the order processor with an SQS queue. What changes for the user experience, and what new failure modes must the team handle?
answer: >-
  The web tier can confirm "order received" immediately, but not the final result — users need a
  status page, a notification or a callback. The team must handle duplicates (idempotent
  processing, or FIFO deduplication), messages that keep failing (DLQ, alarms, redrive), ordering
  assumptions (FIFO with message groups if needed), and a backlog that grows faster than consumers
  scale (backlog-based scaling, retention long enough to survive outages).
```
