---
title: Scaling endpoints and securing capacity
minutes: 25
objectives:
  - Configure Application Auto Scaling for endpoint variants, inference components, provisioned concurrency and asynchronous endpoints
  - Choose scaling metrics and target values from load tests
  - Combine target tracking, step and scheduled scaling, and tune cooldowns
  - Secure GPU capacity and raise Amazon Bedrock throughput
key_points:
  - "Register a scalable target (variant instance count, inference component copy count or provisioned concurrency), then attach target tracking, step or scheduled policies"
  - "SageMakerVariantInvocationsPerInstance is the default metric; high-resolution concurrency metrics scale LLM endpoints faster"
  - "Target value = sustainable requests per second x safety factor (0.5 to start) x 60, because new instances need minutes to start"
  - "Asynchronous endpoints scale on ApproximateBacklogSizePerInstance and start from zero with a step policy on HasBacklogWithoutCapacity"
  - "Scarce GPUs: instance pools fall back across instance types and training plans reserve capacity; Bedrock scales through quotas, cross-Region profiles and tiers"
pretest: [pv-invocations-metric, pv-high-resolution-metric]
labs: [endpoint-config]
---

SageMaker AI endpoints scale through **Application Auto Scaling**: you register a scalable
target with a minimum and maximum, then attach one or more policies.

## What can scale

| Target | Resource ID | Scalable dimension | Typical metric |
|---|---|---|---|
| Real-time variant | `endpoint/churn/variant/AllTraffic` | `sagemaker:variant:DesiredInstanceCount` | `SageMakerVariantInvocationsPerInstance`, or the high-resolution `SageMakerVariantConcurrentRequestsPerModelHighResolution` |
| Inference component | `inference-component/support-llm` | `sagemaker:inference-component:DesiredCopyCount` | `SageMakerInferenceComponentInvocationsPerCopy` or `SageMakerInferenceComponentConcurrentRequestsPerCopyHighResolution` |
| Serverless provisioned concurrency | `endpoint/docs/variant/AllTraffic` | `sagemaker:variant:DesiredProvisionedConcurrency` | `SageMakerVariantProvisionedConcurrencyUtilization` |
| Asynchronous endpoint | `endpoint/transcribe/variant/AllTraffic` | `sagemaker:variant:DesiredInstanceCount` | `ApproximateBacklogSizePerInstance`; `HasBacklogWithoutCapacity` to start from zero |

```python
import boto3

aas = boto3.client("application-autoscaling")
resource_id = "endpoint/churn/variant/AllTraffic"

aas.register_scalable_target(
    ServiceNamespace="sagemaker",
    ResourceId=resource_id,
    ScalableDimension="sagemaker:variant:DesiredInstanceCount",
    MinCapacity=2,   # two Availability Zones
    MaxCapacity=10,  # a cost ceiling; check the instance quota too
)
aas.put_scaling_policy(
    PolicyName="churn-invocations",
    ServiceNamespace="sagemaker",
    ResourceId=resource_id,
    ScalableDimension="sagemaker:variant:DesiredInstanceCount",
    PolicyType="TargetTrackingScaling",
    TargetTrackingScalingPolicyConfiguration={
        "TargetValue": 750.0,  # invocations per instance per minute
        "PredefinedMetricSpecification": {
            "PredefinedMetricType": "SageMakerVariantInvocationsPerInstance",
        },
        "ScaleOutCooldown": 60,
        "ScaleInCooldown": 600,
    },
)
```

## Choosing the target value

1. Load-test one instance (Inference Recommender or your own tool) and find the highest
   requests per second that still meets the latency goal, say **25 RPS** at p99 under 200 ms.
2. Apply a safety factor; AWS suggests **0.5** as a starting point.
3. Convert to the metric's unit, which is invocations per instance **per minute**:
   25 x 0.5 x 60 = **750**.

The headroom matters because a new instance has to launch, pull the image, download the model
and load it, which takes minutes for large models. Smaller or uncompressed artifacts, container
caching and scheduled scaling for known peaks all shorten that gap.

```question
id: pv-q-target-calc
prompt: A load test shows that one instance serves 40 requests per second within the latency goal. Using a safety factor of 0.5, what target value should a SageMakerVariantInvocationsPerInstance policy use?
choices:
  - text: "1,200"
    correct: true
  - text: "20"
    why: The metric counts invocations per minute, not per second.
  - text: "2,400"
    why: That leaves no safety margin.
  - text: "40"
explanation: 40 RPS x 0.5 x 60 seconds = 1,200 invocations per instance per minute.
```

## Policy types

| Policy | How it works | Use for |
|---|---|---|
| **Target tracking** | Adds or removes capacity to keep a metric near the target; separate scale-out and scale-in cooldowns | The default for most endpoints |
| **Step scaling** | A CloudWatch alarm triggers fixed adjustments by breach size | Starting from zero (`HasBacklogWithoutCapacity`), custom aggressive scale-out |
| **Scheduled scaling** | Changes minimum and maximum capacity at set times | Known peaks such as business hours or month-end runs |

A short scale-out cooldown reacts quickly to rising load; a longer scale-in cooldown avoids
removing capacity during short dips, which would cause flapping.

## LLM and GPU endpoints

- LLM requests run for seconds, so invocation counts lag behind real load. The
  **high-resolution concurrent requests** metrics follow in-flight requests and are emitted
  more often, so scale-out starts sooner.
- With **inference components**, each model scales its own copy count. Managed instance
  scaling adds instances when new copies don't fit and removes empty ones; with minimums of
  zero, an idle model costs nothing (the next request waits for a copy to start).
- GPU capacity can be scarce. **Instance pools** (2026) let a variant fall back across up to
  five instance types in priority order. **Training plans** can reserve GPU capacity for an
  endpoint, which the endpoint configuration references. Instance quotas per type also cap
  scale-out, so raise them before launches.

```question
id: pv-q-ic-scaling
prompt: An endpoint hosts three LLMs as inference components with managed instance scaling. Traffic to one of the models triples while the others stay flat. What happens if each component has a target tracking policy?
choices:
  - text: The busy component's copy count rises, and managed instance scaling adds instances if the new copies don't fit on the existing ones
    correct: true
  - text: All three components scale together
    why: Each component has its own scalable target and policy.
  - text: Nothing, because inference components can't scale
  - text: The endpoint switches to serverless inference
explanation: Inference components scale per model, and the instance fleet follows the total resources the copies need.
```

## Scaling Bedrock workloads

Bedrock has no instances to scale, but it does have limits:

- **Quotas** for requests and tokens per minute, per model and Region. Watch the
  `InvocationThrottles` metric, and request increases through Service Quotas.
- **Cross-Region inference profiles** spread requests across Regions; global profiles have the
  most capacity.
- **Tiers and reservations**: Priority for latency, Reserved or Provisioned Throughput for
  guaranteed capacity, batch inference or Flex for work that can wait.
- **Clients** should retry throttled calls with exponential backoff and jitter (the SDKs'
  standard and adaptive retry modes do this).

```card
id: pv-c-scaling-setup
front: Which two Application Auto Scaling calls set up endpoint scaling?
back: register_scalable_target (service namespace sagemaker, resource ID such as endpoint/name/variant/name, scalable dimension, min and max) and put_scaling_policy (target tracking, step or scheduled actions with put_scheduled_action).
```

```card
id: pv-c-target-formula
front: How do you compute a target value for SageMakerVariantInvocationsPerInstance?
back: Sustainable requests per second from a load test x safety factor (0.5 to start) x 60, because the metric counts invocations per instance per minute.
```

```reflect
prompt: "An LLM on a GPU endpoint is busy from 08:00 to 18:00 on weekdays and almost idle at night and on weekends. Design its scaling."
answer: "Host it as an inference component with managed instance scaling. Use target tracking on the high-resolution concurrent requests per copy metric during the day, with a short scale-out and a longer scale-in cooldown. Add a scheduled action that raises the minimum copies at 07:45 so the morning ramp doesn't wait for cold starts, and lowers the minimum to zero at night so idle hours cost nothing. Configure instance pools or a reservation if the GPU type is scarce, and alarm on latency and on failed scale-outs."
```
