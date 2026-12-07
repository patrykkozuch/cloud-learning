---
title: Monitoring generative AI applications and agents
minutes: 25
objectives:
  - Log and measure foundation model usage, latency, errors and throttling
  - Trace model calls, retrieval, agent steps and tool calls end to end
  - Monitor safety and quality with guardrail metrics, grounding checks, online evaluations and user feedback
  - Detect agent failures such as tool-call errors, loops and coordination problems
key_points:
  - "Bedrock model invocation logging records prompts, responses and metadata to S3 or CloudWatch Logs; CloudTrail records only who called which API"
  - "AWS/Bedrock metrics include Invocations, InvocationLatency, InvocationThrottles, InputTokenCount and OutputTokenCount per model"
  - "CloudWatch generative AI observability shows model invocations and agent traces (AgentCore or other frameworks through OpenTelemetry) in curated views"
  - "Guardrail metrics (InvocationsIntervened by policy type and source) and grounding scores turn safety and hallucinations into rates you can alarm on"
  - "Agents fail in new ways - tool errors, loops, handoff ping-pong and runaway token use - which traces, limits and online evaluations expose"
pretest: [mn-invocation-logging, mn-genai-observability]
labs: [genai-usage-costs]
---

A generative AI application can return HTTP 200 with a confident, wrong, unsafe or very
expensive answer. Monitoring has to cover more layers than for a classic model.

| Layer | Watch |
|---|---|
| Usage and cost | Requests and tokens per model, application and tenant; cost per request |
| Performance | Latency, time to first token, throttles |
| Reliability | Errors, retries, fallbacks to another model |
| Safety | Guardrail interventions, prompt attacks, sensitive data |
| Quality | Grounding, judge scores, user feedback, task success |
| Agents | Tool-call errors, steps per task, loops, handoffs |

## Logs and metrics for Bedrock

**Model invocation logging** is configured once per account and Region. It writes request and
response bodies, with the model ID, the caller's identity and token counts, to CloudWatch Logs,
S3 or both (large payloads go to S3). Encrypt the destinations with KMS and restrict who can read
them: they contain whatever users typed. CloudTrail, in contrast, records that `InvokeModel` or
`Converse` was called, by whom, but not the content.

Tag requests so logs can be sliced per application or tenant:

```python
response = runtime.converse(
    modelId="us.amazon.nova-2-lite-v1:0",
    messages=messages,
    requestMetadata={"application": "support-bot", "tenant": tenant_id},
)
usage = response["usage"]  # inputTokens, outputTokens, totalTokens
```

| Metric (namespace AWS/Bedrock) | Use |
|---|---|
| `Invocations`, `InvocationClientErrors`, `InvocationServerErrors` | Traffic and error rates |
| `InvocationLatency` | Latency per model |
| `InvocationThrottles` | Quota pressure; a trigger for quota increases or cross-Region profiles |
| `InputTokenCount`, `OutputTokenCount` | Usage and cost, per model ID |

Service tier dimensions (`ServiceTier`, `ResolvedServiceTier`) show which tier served traffic.

```question
id: mn-q-tenant-usage
prompt: A multi-tenant application calls Bedrock with one IAM role. Finance wants monthly token usage per tenant. What is the simplest approach?
choices:
  - text: Pass the tenant ID in requestMetadata on each call and aggregate token counts from the model invocation logs per tenant
    correct: true
  - text: Read CloudTrail management events
    why: CloudTrail shows the role, not the tenant, and no token counts.
  - text: Divide the monthly bill evenly between tenants
  - text: Create one AWS account per tenant immediately
explanation: Request metadata travels into invocation logs, where Logs Insights or Athena can sum tokens per tenant; application inference profiles per tenant are another option.
```

## Tracing applications and agents

**Amazon CloudWatch generative AI observability** (generally available since October 2025)
brings this together: dashboards for model invocations, and an agents view with sessions, traces
and spans for AgentCore Runtime, Memory and Gateway, or for agents running elsewhere that are
instrumented with OpenTelemetry (for example through the AWS Distro for OpenTelemetry).
CloudWatch Transaction Search stores the spans.

```mermaid
flowchart LR
  R[Request span<br/>4.8 s] --> RET[Retrieve<br/>0.3 s]
  R --> M1[Model call 1<br/>1.1 s, 2,900 tokens]
  R --> T1[Tool: inventory<br/>2.6 s, error]
  R --> M2[Model call 2<br/>0.8 s]
```

A trace like this answers questions that metrics can't: which step was slow, which tool failed,
how many model calls one request needed, and where the tokens went.

## Safety and quality signals

- **Guardrails** publish metrics in the `AWS/Bedrock/Guardrails` namespace, including
  `InvocationsIntervened` by policy type (content, denied topic, word, sensitive information,
  contextual grounding) and by source (input or output). Responses and logs can include a
  guardrail trace showing which policy fired.
- **Grounding**: contextual grounding checks score whether a response is supported by the
  retrieved sources and relevant to the question; judge-based faithfulness scoring on sampled
  responses adds depth.
- **Online evaluations**: AgentCore Evaluations scores a sample of live sessions with built-in
  or custom evaluators and reports to CloudWatch. For other applications, periodic Bedrock
  evaluation jobs can score sampled responses from the invocation logs.
- **User signals**: thumbs up or down, escalations to a human, rephrased repeat questions.
- **Topic drift**: clustering embeddings of incoming prompts shows new user needs or misuse.

```question
id: mn-q-guardrail-spike
prompt: Overnight, input-side guardrail interventions from the prompt attack filter rose tenfold, while output-side interventions stayed flat and answer quality is unchanged. What is the most likely explanation and response?
choices:
  - text: Someone is probing the application with injection or jailbreak attempts; keep the guardrail, investigate the sources and consider rate limits or blocking abusive clients
    correct: true
  - text: The model has regressed and must be replaced
    why: Output interventions and quality are unchanged.
  - text: The guardrail is broken and should be disabled
    why: It is doing its job; disabling it would let the attacks through.
  - text: The knowledge base needs a sync
explanation: Input-side spikes point to what users send, not to what the model produces; the metric dimensions separate the two.
```

## Agent-specific failures

| Failure | What the traces show | Response |
|---|---|---|
| Tool-call errors | Error spans for one tool: bad arguments, authorization failures, timeouts | Fix the tool schema and description or its permissions; alarm on the tool's error rate |
| Loops | The same tool called repeatedly with the same arguments | Iteration limits and loop detection |
| Handoff ping-pong | Two agents alternating on one task in multi-agent setups | Handoff limits and clearer routing instructions |
| Runaway cost | Token use per session far above normal | Per-session token budgets and alarms |
| Policy denials | Gateway or Cedar policy denials | Review whether the policy or the agent is wrong |

```card
id: mn-c-bedrock-observability
front: Which tools show what a Bedrock application is doing?
back: Invocation logging (prompts, responses, identity, tokens to S3 or CloudWatch Logs), AWS/Bedrock metrics (invocations, latency, throttles, token counts), CloudTrail (API calls only), guardrail metrics and traces, and CloudWatch generative AI observability for traces of models and agents.
```

```card
id: mn-c-agent-failures
front: Which agent failures should monitoring detect?
back: Tool-call errors, loops of repeated calls, handoff ping-pong between agents, runaway token use per session and policy denials; traces locate them, and limits, alarms and online evaluations keep them in check.
```

```reflect
prompt: "Your RAG support assistant on Bedrock goes live next week. Which logs, metrics, alarms and quality checks would you have in place on day one?"
answer: "Model invocation logging to S3 (KMS, restricted access) with request metadata for application and tenant; CloudWatch alarms on InvocationThrottles, server errors and p95 InvocationLatency; token usage dashboards per tenant with a budget alarm; guardrail metrics with alarms on spikes in input and output interventions; contextual grounding checks and a daily judge-based faithfulness evaluation of sampled conversations; retrieval traces showing which documents were used; user feedback captured per answer; and a weekly review that adds failures to the evaluation test set."
```
