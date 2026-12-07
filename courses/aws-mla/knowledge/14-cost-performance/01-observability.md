---
title: Observing ML workloads
minutes: 25
objectives:
  - Read SageMaker AI endpoint and training metrics to locate latency and utilization problems
  - Use CloudWatch Logs Insights, X-Ray and AgentCore Observability to troubleshoot individual requests
  - Build operational dashboards in CloudWatch and business dashboards in QuickSight
  - Use SageMaker AI's built-in inference metrics and endpoint recommendations
key_points:
  - "Endpoint metrics include Invocations, ModelLatency and OverheadLatency (in microseconds) and error counts; instance metrics report CPU, memory, GPU, GPU memory and disk utilization summed across cores"
  - "Training jobs publish instance utilization and the custom metrics you extract with regular expressions; their logs go to CloudWatch Logs"
  - "X-Ray and OpenTelemetry traces follow single requests across API Gateway, Lambda, endpoints and agents"
  - "CloudWatch dashboards with metric math serve engineers; QuickSight (now AWS Quick Sight) over Athena and Redshift serves business owners"
  - "Since 2026, SageMaker AI emits detailed inference metrics and flags latency drift, idle GPUs and missed optimizations on generative AI endpoints"
pretest: [cp-model-latency, cp-cpu-utilization]
labs: [genai-usage-costs]
---

Cost and performance problems look alike from the outside: slow, expensive, or both. The fix
depends on where time and money go, which is what observability shows.

## Endpoint metrics

| Namespace | Metrics | Notes |
|---|---|---|
| `AWS/SageMaker` | `Invocations`, `InvocationsPerInstance`, `Invocation4XXErrors`, `Invocation5XXErrors` | Per endpoint and variant (and inference component) |
| `AWS/SageMaker` | `ModelLatency`, `OverheadLatency` | In **microseconds**: time in the container, and time SageMaker AI adds |
| `AWS/SageMaker` | `ModelSetupTime` | Serverless cold-start time |
| `/aws/sagemaker/Endpoints` | `CPUUtilization`, `MemoryUtilization`, `DiskUtilization`, `GPUUtilization`, `GPUMemoryUtilization` | CPU and GPU values are **summed across cores or devices**: 4 vCPUs peak at 400% |

| Symptom | Likely cause | Next step |
|---|---|---|
| Clients see high latency, ModelLatency is low | Time outside SageMaker AI: client, network, API layer | Trace the request end to end |
| High ModelLatency, CPU or GPU near its maximum | Not enough capacity | Scale out, or a faster instance, compilation or quantization |
| High ModelLatency, low utilization | Inefficient serving code (single worker, no batching), slow calls from the container | Profile the container, add workers, batch requests |
| 5XX errors with memory near 100% | Out of memory | Bigger instance, smaller batches, fix leaks |
| High ModelSetupTime on serverless | Cold starts | Provisioned concurrency |

```question
id: cp-q-latency-gap
prompt: Clients measure 900 ms per request, while the endpoint reports ModelLatency of about 40 ms and OverheadLatency of about 15 ms. Where should the team look next?
choices:
  - text: Outside SageMaker AI - the client, network path and any API layer in front of the endpoint - using end-to-end traces
    correct: true
  - text: Inside the model container
    why: The container accounts for only about 40 ms.
  - text: The training job
  - text: The endpoint's GPU memory
explanation: When endpoint metrics explain only a small part of the latency, the rest is spent before or after SageMaker AI.
```

## Training jobs

- Instance metrics (`/aws/sagemaker/TrainingJobs`) show CPU, GPU, memory and disk use per host,
  such as `algo-1` and `algo-2`.
- **Metric definitions** extract values such as `validation:auc` from the logs with regular
  expressions and publish them as metrics for tuning and alarms.
- Logs land in the `/aws/sagemaker/TrainingJobs` log group, one stream per host.
- Low GPU with high CPU means the input pipeline is the bottleneck. SageMaker Profiler is being
  retired in June 2027 and Debugger stopped accepting new customers in July 2026, so use framework
  profilers (such as the PyTorch profiler) and CloudWatch utilization for new work.

## Logs and traces

CloudWatch Logs Insights finds individual slow requests in structured application logs:

```
fields @timestamp, requestId, variant, latencyMs
| filter latencyMs > 1000
| sort latencyMs desc
| limit 20
```

**AWS X-Ray** (or OpenTelemetry traces stored in CloudWatch) follows one request through API
Gateway, Lambda and the call to the SageMaker AI endpoint or Bedrock, and shows a service map.
For agents, **AgentCore Observability** records sessions, traces and spans for model calls and
tool calls, with latency and token use, in CloudWatch.

## Dashboards

| Audience | Tool | Content |
|---|---|---|
| Engineers and on-call | CloudWatch dashboards (with cross-account observability for many accounts) | Invocations, latency percentiles, error rates, utilization, drift and token metrics |
| Business owners | Amazon QuickSight (now AWS Quick Sight) over Athena or Redshift | Predictions joined with outcomes, cost per prediction, A/B results |

**Metric math** turns raw counts into what people care about, such as an error rate:
`100 * m_errors / m_invocations`, where `m_errors` is `Invocation5XXErrors` and `m_invocations`
is `Invocations`. Alarms can watch the expression directly.

```question
id: cp-q-error-rate
prompt: The team wants an alarm when more than 1% of an endpoint's invocations fail with server errors, regardless of traffic volume. How should it be built?
choices:
  - text: An alarm on a metric math expression, 100 x Invocation5XXErrors / Invocations, with a threshold of 1
    correct: true
  - text: An alarm on Invocation5XXErrors greater than 10
    why: A fixed count means different rates at different traffic levels.
  - text: An alarm on CPUUtilization
  - text: A daily Logs Insights query
    why: Too slow for alerting.
explanation: Rates from metric math stay meaningful as traffic grows and shrinks.
```

## Built-in recommendations

Two 2026 additions reduce the custom work:

- SageMaker AI emits detailed inference metrics through OpenTelemetry, with a prebuilt
  CloudWatch dashboard.
- For generative AI endpoints, SageMaker AI watches response time and GPU use by default and
  sends an AWS Health notification for persistent latency drift, idle GPUs or missed
  optimizations (such as an outdated serving container). Generative AI inference recommendations
  then compare alternative configurations on latency, throughput and cost per million tokens,
  without touching the production endpoint.

```card
id: cp-c-endpoint-metrics
front: Which SageMaker AI endpoint metrics locate latency and capacity problems?
back: ModelLatency (container time) and OverheadLatency (SageMaker AI time), both in microseconds; Invocations and 4XX/5XX errors; CPU, memory, GPU, GPU memory and disk utilization per instance (summed across cores); ModelSetupTime for serverless cold starts.
```

```card
id: cp-c-dashboards
front: CloudWatch dashboards or QuickSight?
back: CloudWatch dashboards (with metric math and cross-account observability) for operational metrics used by engineers; QuickSight, now AWS Quick Sight, for business dashboards over Athena, Redshift and other data sources.
```

```reflect
prompt: "An LLM endpoint's p95 latency doubled this week while traffic stayed flat. Describe how you would find the cause with the tools in this lesson."
answer: "Check whether ModelLatency or OverheadLatency rose, or only client latency. If ModelLatency rose with flat traffic, compare GPU and GPU memory utilization and the request mix in logs (longer prompts or outputs raise latency per request), look at a few slow traces to see which part grew (prefill or generation, a downstream call), and check for recent changes such as a new container image or configuration. A SageMaker AI Health notification may already flag latency drift and suggest a configuration to test."
```
