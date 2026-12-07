---
title: Releasing models safely
minutes: 25
objectives:
  - Choose between all-at-once, canary, linear and rolling deployments for SageMaker AI endpoints
  - Configure baking periods and alarm-based automatic rollback
  - Compare models on live traffic with shadow tests and A/B tests
  - Plan rollback for models, prompts and agents
key_points:
  - "Blue/green deployments build a new fleet and shift traffic all at once, in a canary step or in linear steps; rolling deployments replace instances in batches"
  - "A baking period watches CloudWatch alarms after each shift; any alarm in ALARM state rolls traffic back to the old fleet"
  - "Shadow tests copy traffic to a candidate whose responses are only logged; A/B tests split real traffic to measure business impact"
  - "Rollback is fast only if the previous model, endpoint configuration and prompt version still exist"
  - "Alarms should reflect user impact: errors, latency and model-specific signals such as the prediction distribution"
pretest: [mo-canary, mo-shadow-test]
labs: [endpoint-config]
---

Offline metrics can't prove that a model works in production: traffic differs, containers
differ, clients send surprises. Safe releases limit how many requests a bad version can hurt and
undo it automatically.

## Deployment guardrails

```mermaid
flowchart LR
  A[Blue fleet<br/>serves 100%] --> B[Green fleet<br/>provisioned]
  B --> C[Canary<br/>10% to green]
  C --> D{Alarms quiet<br/>while baking?}
  D -- yes --> E[Shift the rest]
  D -- no --> R[Roll back to blue]
  E --> F{Alarms quiet<br/>during final wait?}
  F -- yes --> G[Terminate blue]
  F -- no --> R
```

| Mode | How traffic moves | Extra capacity | Use for |
|---|---|---|---|
| **All at once** (blue/green) | Everything moves once green is ready; blue is kept during a final baking period | A full second fleet | Low-risk changes |
| **Canary** | A small share (instances or percent), a baking period, then the rest | A full second fleet | Most production model releases |
| **Linear** | Equal steps, each followed by baking | A full second fleet | The most cautious releases |
| **Rolling** | Instances are replaced in batches, each batch baked; rollback also in batches | One batch | Large or scarce GPU fleets |

```python
sm.update_endpoint(
    EndpointName="churn",
    EndpointConfigName="churn-v9",
    DeploymentConfig={
        "BlueGreenUpdatePolicy": {
            "TrafficRoutingConfiguration": {
                "Type": "CANARY",
                "CanarySize": {"Type": "CAPACITY_PERCENT", "Value": 10},
                "WaitIntervalInSeconds": 600,  # baking period after the canary
            },
            "TerminationWaitInSeconds": 600,  # keep blue for a while after the full shift
            "MaximumExecutionTimeoutInSeconds": 3600,
        },
        "AutoRollbackConfiguration": {
            "Alarms": [{"AlarmName": "churn-5xx-rate"}, {"AlarmName": "churn-p99-latency"}],
        },
    },
)
```

## Choosing rollback alarms

Rollback is only as good as its alarms. Combine:

- **Errors**: `Invocation5XXErrors` and `Invocation4XXErrors` (a jump in client errors can mean
  an input contract change).
- **Latency**: `ModelLatency` and `OverheadLatency` at a high percentile.
- **Model behavior**: a custom metric such as the share of positive predictions or the average
  score, published by the application. A model can return HTTP 200 and still be wrong.

Alarms must be able to fire within the baking period, so use short periods and enough
datapoints; a canary that receives 1% of a low-traffic endpoint may never trip any alarm.

```question
id: mo-q-silent-failure
prompt: A canary release of a credit model had no errors and normal latency, so it was promoted. Afterwards, approvals dropped by half because the new version used a feature in the wrong unit. Which alarm would have caught it during the baking period?
choices:
  - text: An alarm on a custom metric of the approval rate (or mean score) per variant compared with its normal range
    correct: true
  - text: A longer timeout on the endpoint
  - text: An alarm on CPU utilization
    why: Wrong inputs don't change resource use.
  - text: An alarm on Invocation4XXErrors only
    why: The requests were valid, so no client errors occurred.
explanation: Infrastructure metrics catch broken services; model-level metrics catch wrong answers that look healthy.
```

## Testing on live traffic without risk

| Technique | Users see | Measures | How on SageMaker AI |
|---|---|---|---|
| **Shadow test** | Only production responses | Latency, errors and prediction differences on real inputs | Shadow variants in the endpoint configuration, or a managed shadow test (inference experiment) with a comparison dashboard |
| **A/B test** | Responses from both models, by weight | Business outcomes such as conversion | Production variants with weights, or clients choosing `TargetVariant`; outcomes logged per variant |
| **Canary release** | Mostly the old model, briefly | Operational health of the new version | Deployment guardrails |

A shadow test answers "is it safe?", an A/B test answers "is it better for the business?". A
typical sequence is shadow test, then A/B test, then canary release of the winner. Agents can
be compared the same way: AgentCore can split traffic between agent variants through a gateway
and score them with online evaluations.

```question
id: mo-q-ab-significance
prompt: After three days of an A/B test with 5% of traffic, the new model shows a 0.4% higher conversion rate. What should the team check before declaring a winner?
choices:
  - text: Whether the difference is statistically significant given the sample sizes, and whether it holds across segments and weekdays
    correct: true
  - text: Nothing; any positive difference proves the new model is better
    why: Small differences on small samples are often noise.
  - text: Only the training accuracy of each model
  - text: Whether the new model is larger
explanation: A/B tests need enough traffic and time for a reliable conclusion, and segment checks catch improvements that hurt some groups.
```

## Planning rollback

| Release | Fast rollback |
|---|---|
| Model on an endpoint | Keep the previous model and endpoint configuration; `UpdateEndpoint` back, or let alarms roll back automatically |
| Model version in the registry | Mark the bad version Rejected so automation can't redeploy it |
| Prompt | Point the application back to the previous prompt version |
| Agent on AgentCore Runtime | Point the production endpoint back to the previous runtime version |
| Infrastructure | Redeploy the previous template version; CloudFormation rolls back failed updates |

```card
id: mo-c-deployment-modes
front: All at once, canary, linear or rolling?
back: All at once - full shift after the new fleet is ready, then a final bake. Canary - small share, bake, then the rest. Linear - equal steps with bakes. Rolling - replace instances in batches, needing only one batch of extra capacity. All can roll back automatically on CloudWatch alarms.
```

```card
id: mo-c-shadow-ab-canary
front: Shadow test, A/B test or canary - which question does each answer?
back: Shadow test - is the new model safe and how do its predictions differ on real traffic, with no user impact? A/B test - does it improve business outcomes? Canary - does the release work operationally before it takes all traffic?
```

```reflect
prompt: "Plan the release of a new fraud model that should replace production next month. Which steps would you run, in which order, and what would trigger a rollback?"
answer: "First a shadow test for one to two weeks to compare latency, errors and score distributions on real traffic. Then an A/B test on a small share to compare fraud caught and false-positive reviews, checking significance and segments. Finally a canary release with a ten-minute baking period, rolling back automatically on alarms for 5XX errors, p99 latency and a custom metric of the share of flagged transactions outside its normal band. The previous endpoint configuration stays in place for a manual rollback, and a bad registry version is marked Rejected."
```
