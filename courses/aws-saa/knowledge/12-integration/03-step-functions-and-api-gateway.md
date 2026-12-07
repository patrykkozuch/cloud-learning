---
title: Orchestration and APIs — Step Functions and API Gateway
minutes: 25
objectives:
  - Orchestrate multi-step processes with Step Functions, including retries, error handling and human approval
  - Choose between Standard and Express workflows
  - Choose between REST, HTTP and WebSocket APIs in API Gateway, and protect them with authorizers and throttling
key_points:
  - Step Functions runs state machines that call AWS services directly, with built-in retries, catches, parallel and map states
  - Standard workflows run up to a year with exactly-once execution; Express workflows run up to five minutes at very high rates and low cost
  - The .sync and waitForTaskToken patterns wait for jobs and for callbacks such as human approvals
  - API Gateway REST APIs offer API keys, usage plans, caching and private endpoints; HTTP APIs are cheaper and simpler; WebSocket APIs keep connections open
  - Throttling, authorizers (IAM, Cognito, Lambda, JWT) and AWS WAF protect APIs and their backends
pretest: [sfn-standard-vs-express, apigw-usage-plans]
labs: [event-driven-workflow]
---

## AWS Step Functions

**Choreography** (services reacting to each other's events) keeps services loosely coupled, but
a business process spread across many event handlers is hard to follow and to fix.
**Orchestration** with **Step Functions** puts the process in one place: a **state machine**
written in the Amazon States Language (JSON), shown as a diagram, with every execution's history.

- **Task** states call AWS services directly — DynamoDB, SQS, SNS, ECS, Glue, SageMaker, Bedrock and
  more than 200 others through SDK integrations — or invoke Lambda for custom logic.
- **Choice**, **Wait**, **Parallel** and **Map** states add branching, delays, concurrency and
  iteration; a **distributed map** fans out over millions of S3 objects.
- **Retry** (with `IntervalSeconds`, `MaxAttempts`, `BackoffRate`) and **Catch** (route errors to
  a compensation path) replace hand-written error handling.
- Integration patterns: **request-response** (call and continue), **run a job** (`.sync` — wait
  for a Glue job, ECS task or Batch job to finish), and **wait for callback**
  (`.waitForTaskToken` — pause, at no cost, until something returns the token, such as a human
  approving in an email link).

| | Standard | Express |
|---|---|---|
| Maximum duration | 1 year | 5 minutes |
| Execution semantics | Exactly-once | At-least-once (asynchronous) or at-most-once (synchronous) |
| Pricing | Per state transition | Per execution and duration |
| Fits | Long-running, auditable business processes, human steps | High-volume, short event processing, such as IoT ingestion or streaming transforms |

```question
id: sfn-human-approval
prompt: >-
  An expense workflow must pause after an employee submits a claim until a manager approves or
  rejects it, which can take several days, without paying for compute while waiting. What should
  be used?
choices:
  - text: A Step Functions Standard workflow with a task that uses the waitForTaskToken callback pattern
    correct: true
  - text: A Lambda function that polls a database for the approval
    why: Lambda runs for at most 15 minutes and polling costs money.
  - text: A Step Functions Express workflow with a Wait state
    why: Express workflows run for at most five minutes.
  - text: An SQS delay queue
    why: Delays are limited to 15 minutes and do not model approvals.
explanation: The callback pattern pauses the execution until the approval sends back the task token; Standard workflows can wait up to a year.
```

## Amazon API Gateway

API Gateway is a managed front door for APIs: it accepts requests, authenticates and throttles
them, and passes them to Lambda, HTTP endpoints, AWS services or private resources in a VPC.

| | REST API | HTTP API | WebSocket API |
|---|---|---|---|
| For | Full-featured APIs | Low-cost, low-latency proxies to Lambda or HTTP backends | Two-way, long-lived connections (chat, live dashboards) |
| Extras | API keys and usage plans, caching, request validation, transformations, private APIs, edge-optimized endpoints, AWS WAF | JWT authorizers, automatic deployments, private integrations through VPC links | Route selection on message content |

Protecting the API and its backend:

- **Authorizers**: IAM (signed requests), **Amazon Cognito user pools**, **Lambda authorizers** for
  custom tokens, and **JWT authorizers** on HTTP APIs.
- **Throttling**: account-level limits per Region (by default 10,000 requests per second with a
  5,000-request burst), plus per-stage and per-method limits. Excess requests get HTTP 429.
- **Usage plans with API keys** (REST) set per-client rate limits and quotas — for example, for
  partners on different tiers.
- **Caching** (REST) serves repeated responses without calling the backend.
- **Endpoint types**: **edge-optimized** (through CloudFront, for global clients), **regional**,
  and **private** (reachable only through an interface VPC endpoint).

Integrations time out after 29 seconds by default (REST regional and private APIs can request
more), and payloads are limited to 10 MB. For long jobs, have the API start the work — put a
message on a queue or start a Step Functions execution — and return at once.

:::exam
"Partner tiers with different request quotas" → **usage plans and API keys**. "Reduce backend
load for repeated GET requests" → **API Gateway caching** (or CloudFront). "Cheapest API in front
of Lambda" → **HTTP API**. "Real-time two-way messages" → **WebSocket API**. "API reachable only
from our VPCs" → **private REST API**. "Long-running process behind an API" → **API Gateway →
SQS or Step Functions**, asynchronously.
:::

```card
id: c-apigw-types
front: REST, HTTP or WebSocket API?
back: REST — most features (API keys, usage plans, caching, validation, private and edge-optimized endpoints, WAF). HTTP — cheaper and faster, JWT authorizers, fewer features. WebSocket — persistent two-way connections.
```

```question
id: apigw-async-job
prompt: >-
  A mobile app calls an API Gateway endpoint that starts a report generation taking 3 to 10
  minutes. Clients receive 504 errors. What is the BEST redesign?
choices:
  - text: Have the API start a Step Functions execution (or enqueue an SQS message) and return a job ID at once; the client polls or is notified when the report is ready
    correct: true
  - text: Increase the Lambda function timeout to 15 minutes
    why: The API's integration timeout still ends the request long before.
  - text: Switch from a REST API to an HTTP API
    why: HTTP APIs have a 30-second maximum integration timeout.
  - text: Enable API caching
    why: Every report is new; caching does not shorten processing.
explanation: Long work should run asynchronously behind the API, which returns quickly with a way to fetch the result.
```

```reflect
prompt: When would you orchestrate a process with Step Functions, and when would you let services react to EventBridge events instead?
answer: >-
  Orchestrate when the process has a defined order, needs coordinated error handling or
  compensation, waits for jobs or people, and must be auditable as one execution — order
  fulfilment, approvals, data pipelines. Choreograph with events when independent services react
  to facts in their own way and should not know about each other — notifications, analytics,
  cache updates. Many systems mix both: events start workflows, and workflows publish events.
```
