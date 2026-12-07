---
title: AWS Lambda
minutes: 30
objectives:
  - Describe synchronous, asynchronous and event source mapping invocations and how each retries
  - Control Lambda scaling with reserved and provisioned concurrency, and reduce cold starts
  - Connect functions to VPC resources and databases safely
  - Recognize Lambda's limits and when another compute service fits better
key_points:
  - Lambda runs code on demand, scales automatically, and bills per request and per millisecond of duration
  - Synchronous callers handle errors; asynchronous invocations retry twice and can send failures to a destination or DLQ; event source mappings poll SQS, Kinesis and DynamoDB Streams
  - Reserved concurrency caps and guarantees a function's concurrency; provisioned concurrency and SnapStart cut cold starts
  - Functions in a VPC reach private resources through ENIs, and need NAT or VPC endpoints for AWS APIs; use RDS Proxy for relational databases
  - Limits — 15 minutes, 10,240 MB memory, 6 MB synchronous and 1 MB asynchronous payloads
pretest: [lambda-async-failures, lambda-reserved-concurrency]
---

**AWS Lambda** runs your function when an event arrives: an HTTP request through API Gateway or a
function URL, a file landing in S3, a message in a queue, a schedule. There are no servers to
manage; Lambda scales from zero to thousands of concurrent executions and bills per request and
per millisecond of execution, in proportion to the memory you configure.

## How functions are invoked

| Model | Examples | Errors |
|---|---|---|
| **Synchronous** | API Gateway, function URLs, ALB, SDK `Invoke` | Returned to the caller, which decides whether to retry |
| **Asynchronous** | S3 events, SNS, EventBridge | Lambda queues the event and retries twice; failures go to an **on-failure destination** or a **dead-letter queue** |
| **Event source mapping** (polling) | SQS, Kinesis, DynamoDB Streams, MSK | Lambda polls and invokes with batches; a failed SQS batch returns to the queue (report partial batch failures to retry only the failed messages), a failed stream batch blocks its shard until it succeeds, expires or is bisected |

**Destinations** send the result of asynchronous invocations — success or failure — to SQS, SNS,
EventBridge or another function, with details of the invocation; they are the modern
alternative to DLQs.

## Scaling and concurrency

**Concurrency** is the number of requests being processed at the same moment. Each account has a
Regional concurrency limit (1,000 by default, raisable), shared by all functions; each function
can add up to 1,000 concurrent executions every 10 seconds.

- **Reserved concurrency** guarantees a function a share of the pool **and caps it**. Use it to
  protect a downstream database from a flood of invocations, or to stop one function starving
  the others. Setting it to 0 stops a function.
- **Provisioned concurrency** keeps execution environments initialized, so requests avoid **cold
  starts** (initializing the runtime and your code). It costs money while provisioned; schedule it
  for known peaks.
- **SnapStart** (Java, Python, .NET) restores functions from a snapshot of an initialized
  environment, cutting cold starts at little or no cost.
- **Memory** also sets CPU: more memory gives proportionally more CPU, so CPU-bound functions
  can be cheaper with more memory because they finish sooner. **Graviton (arm64)** functions offer
  better price-performance.

```question
id: lambda-protect-db
prompt: >-
  A Lambda function processes messages from an SQS queue and writes to a database that supports at
  most 50 concurrent connections. During spikes, Lambda scales out and the database fails. What
  should be done with the LEAST effort?
choices:
  - text: Set a maximum concurrency of 50 or less on the event source mapping (or reserved concurrency on the function)
    correct: true
  - text: Increase the function's memory
    why: More memory makes each invocation faster, not fewer at once.
  - text: Switch the queue to FIFO
    why: Ordering does not limit concurrency enough, and changes the producers.
  - text: Add provisioned concurrency of 50
    why: Provisioned concurrency pre-warms environments; it does not cap scaling.
explanation: Capping concurrency limits simultaneous database connections; the queue holds the rest of the work.
```

## Networking and data access

By default a function runs in a Lambda-managed network with internet access. Attached to **your
VPC**, it gets network interfaces in your private subnets and can reach RDS, ElastiCache or
internal APIs — but then reaches the internet and AWS APIs only through a **NAT gateway** or
**VPC endpoints**, like any private resource. Its permissions come from its **execution role**.

Thousands of short-lived functions can exhaust a relational database's connections: put **RDS
Proxy** in between. Secrets belong in Secrets Manager or Parameter Store (with the Parameters and
Secrets Lambda extension caching them), not in environment variables in plain text.

## Limits and alternatives

| Limit | Value |
|---|---|
| Maximum duration | 15 minutes |
| Memory | 128 MB to 10,240 MB (up to 6 vCPUs) |
| Ephemeral storage (`/tmp`) | 512 MB to 10 GB |
| Payload | 6 MB synchronous, 1 MB asynchronous |
| Deployment package | 50 MB zipped upload (250 MB unzipped), or a container image up to 10 GB |

Work that runs longer than 15 minutes belongs in **ECS/Fargate**, **AWS Batch** or **Step
Functions** (which can also coordinate many shorter functions). Newer options extend Lambda
itself: **Lambda durable functions** (2025) checkpoint multi-step code and can pause for up to a
year without paying for idle time, and **Lambda Managed Instances** (2025) run functions on EC2
instances in your account — for steady, high-volume workloads that benefit from EC2 pricing such
as Savings Plans.

:::exam
"Spiky, event-driven, short tasks, no servers" → **Lambda**. "Runs longer than 15 minutes" → not
Lambda (ECS/Fargate, Batch). "Cold starts hurt latency" → **provisioned concurrency** (or
SnapStart). "Protect a downstream system" → **reserved concurrency** or SQS maximum concurrency.
"Too many database connections from Lambda" → **RDS Proxy**. "Failed asynchronous events must
not be lost" → **on-failure destination or DLQ**.
:::

```card
id: c-lambda-concurrency
front: Reserved vs provisioned concurrency?
back: Reserved — guarantees and caps a function's share of the account's concurrency (no extra charge). Provisioned — keeps environments initialized to avoid cold starts (charged while configured).
```

```question
id: lambda-image-thumbnails
domain: cost
prompt: >-
  Users upload about 2,000 images a day at irregular times. Each upload needs a thumbnail, which
  takes about 2 seconds to create. What is the MOST cost-effective design?
choices:
  - text: An S3 event notification that invokes a Lambda function to create the thumbnail
    correct: true
  - text: An EC2 instance that polls the bucket every minute
    why: Pays for an instance around the clock for about an hour of work a day.
  - text: An ECS service on Fargate with two always-running tasks
    why: Always-on capacity for occasional work.
  - text: An EMR cluster triggered nightly
    why: Big data tooling for a tiny workload, and thumbnails would be late.
explanation: Lambda runs only when an image arrives and bills only for those seconds.
```

```reflect
prompt: A function behind API Gateway has a p99 latency of 3 seconds, mostly from cold starts of a Java runtime. Which options would you compare, and what does each cost?
answer: >-
  SnapStart first — it restores initialized snapshots and costs little (for Java, nothing extra).
  Then provisioned concurrency sized to the steady traffic, possibly scheduled for business hours,
  which removes cold starts but is billed while configured. Code changes help too: lazy loading,
  smaller dependencies, initializing clients outside the handler. More memory speeds up
  initialization. Measure each with the init duration in the logs.
```
