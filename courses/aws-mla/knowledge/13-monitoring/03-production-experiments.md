---
title: Monitoring experiments and ML pipelines
minutes: 20
objectives:
  - Analyze A/B tests with per-variant metrics, logged outcomes and significance tests
  - Detect failures in data, training and inference pipelines with events, metrics and alarms
  - Catch silent failures with freshness, volume and heartbeat checks
  - Use dashboards, anomaly detection and DevOps Guru for operational visibility
key_points:
  - "Endpoint metrics carry EndpointName and VariantName dimensions; the InvokedProductionVariant response field lets applications log outcomes per variant"
  - "Fix the sample size and duration before an A/B test, test significance, keep users on one variant, and check segments"
  - "SageMaker AI jobs and pipelines, Step Functions, Glue and AWS Batch emit state change events and metrics that can drive alarms and notifications"
  - "Silent failures (stale data, empty outputs, skipped runs) need freshness, volume and heartbeat checks that treat missing data as breaching"
  - "CloudWatch anomaly detection learns a metric's normal band; Amazon DevOps Guru finds anomalies across application resources"
pretest: [mn-invoked-variant, mn-pipeline-failures]
---

Monitoring a model also means monitoring everything around it: the experiments that decide
which model wins, and the pipelines that feed, train and run it.

## Analyzing A/B tests

SageMaker AI endpoint metrics (`Invocations`, `ModelLatency`, `Invocation5XXErrors`) have a
`VariantName` dimension, so operational health is visible per variant. Business outcomes need
more: log the request ID, the `InvokedProductionVariant` returned by `InvokeEndpoint` and the
user, then join the later outcome (a purchase, a repaid loan) in Athena.

```python
import math


def two_proportion_z(conv_a: int, n_a: int, conv_b: int, n_b: int) -> float:
    """z statistic for the difference in conversion rates of variants A and B."""
    p_a, p_b = conv_a / n_a, conv_b / n_b
    pooled = (conv_a + conv_b) / (n_a + n_b)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    return (p_b - p_a) / se  # |z| above 1.96 is significant at the 5% level, two-sided
```

| Pitfall | Effect | Remedy |
|---|---|---|
| Stopping as soon as one variant looks better ("peeking") | Many false winners | Fix sample size and duration in advance with a power analysis |
| Users switching between variants | Diluted effects, confusing experience | Assign by user: hash the user ID and pass `TargetVariant` |
| Novelty effects | Early lift that fades | Run long enough to cover weekly cycles |
| Only one metric | A win that hurts something else | Watch guardrail metrics (latency, complaints, revenue per user) |
| Averages only | Hidden harm to a segment | Break results down by segment |

```question
id: mn-q-sticky
prompt: During an A/B test of two recommendation models, the same user sees recommendations from different models on each page load, which confuses users and blurs the results. How should requests be routed?
choices:
  - text: Assign each user to a variant by hashing the user ID and pass that variant as TargetVariant on every request
    correct: true
  - text: Keep the random per-request split and run the test longer
    why: Per-request randomization keeps mixing both models for every user.
  - text: Use a shadow variant instead
    why: Shadow responses never reach users, so business effects can't be measured.
  - text: Change the variant weights every hour
explanation: User-level assignment gives each user a consistent experience and makes outcomes attributable to one model.
```

## Watching ML pipelines

| Source | Signals | Typical routing |
|---|---|---|
| SageMaker AI training, processing and transform jobs | State change events (for example "SageMaker Training Job State Change" with status Failed), logs | EventBridge rule to SNS or a remediation function |
| SageMaker Pipelines | Execution and step status change events | EventBridge rule to SNS or the team's chat channel |
| Step Functions | `ExecutionsFailed` and `ExecutionsTimedOut` metrics, execution status events | CloudWatch alarm |
| AWS Glue jobs and Data Quality | Job state events, data quality results and scores | EventBridge rule, alarm on the score |
| AWS Batch | Job state change events | EventBridge rule |
| Lambda | `Errors`, `Throttles`, on-failure destinations and dead-letter queues | Alarm, DLQ depth alarm |
| Kinesis and Firehose ingestion | Incoming records, delivery success, iterator age | Alarms on falling volume or growing lag |

## Silent failures

The worst failures raise no errors: a feed stops, a schedule is disabled, a job writes empty
output. Check for them explicitly:

- **Freshness**: the newest record's timestamp (Glue Data Quality has a freshness rule).
- **Volume**: rows or files per run against the expected range.
- **Completeness of outputs**: batch transform output records against input records.
- **Heartbeats**: each successful run publishes a metric; an alarm fires when it is missing,
  with **missing data treated as breaching**.

```question
id: mn-q-heartbeat
prompt: A nightly batch scoring workflow didn't run for three nights because its schedule was accidentally disabled, and no alarm fired. What is the most reliable detection?
choices:
  - text: Publish a success metric at the end of each run and alarm when it is absent for more than 25 hours, treating missing data as breaching
    correct: true
  - text: Alarm on failed executions only
    why: A run that never starts never fails.
  - text: Check the console every week
  - text: Alarm on endpoint latency
explanation: Heartbeat alarms catch work that silently stops, which error-based alarms can't.
```

## Dashboards and anomaly detection

A useful model dashboard puts four layers side by side: **operations** (invocations, latency,
errors, instances), **model** (drift per feature, mean score, positive rate), **data**
(freshness, data quality score) and **business** (conversion per variant). CloudWatch dashboards
suit engineers; Amazon QuickSight over Athena suits business owners (module 14).

- **CloudWatch anomaly detection** learns a metric's expected band, including daily and weekly
  patterns, and alarms when values leave it.
- **Amazon DevOps Guru** analyzes metrics, events and logs across the resources of an
  application (for example the Lambda functions, API Gateway and DynamoDB around an inference
  API) and groups anomalies into insights with recommendations.

```card
id: mn-c-ab-analysis
front: How do you analyze an A/B test between two production variants?
back: Log request ID, InvokedProductionVariant and user; join later outcomes in Athena; compare per-variant rates with a significance test after a sample size fixed in advance; keep users on one variant; check segments and guardrail metrics.
```

```card
id: mn-c-silent-failures
front: Which checks catch silent pipeline failures?
back: Freshness of the newest data, expected volumes of rows or files, output counts against input counts, and heartbeat metrics with alarms that treat missing data as breaching.
```

```reflect
prompt: "List the alarms and events you would set up for a weekly retraining workflow (Glue preparation, a SageMaker pipeline, a deployment step) and its production endpoint."
answer: "EventBridge rules for failed Glue job runs, failed SageMaker pipeline executions and failed deployment steps, routed to SNS; a Glue Data Quality score alarm and a freshness rule on the input data; a heartbeat metric published after each successful run with a missing-data alarm after eight days; on the endpoint, alarms on 5XX errors, p99 ModelLatency and instance count at maximum, an anomaly detection alarm on the mean prediction score, per-feature drift alarms, and a dashboard combining these with the business KPI."
```
