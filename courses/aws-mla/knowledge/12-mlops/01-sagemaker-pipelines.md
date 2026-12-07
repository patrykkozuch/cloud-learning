---
title: Orchestrating with SageMaker Pipelines
minutes: 25
objectives:
  - Design a training pipeline with processing, training, evaluation, condition and registration steps
  - Use parameters, property files, caching, retries and selective execution
  - Register models with an approval status and trace their lineage
  - Start pipelines on schedules and events
key_points:
  - "SageMaker Pipelines runs a serverless graph of steps (processing, training, tuning, transform, condition, fail, Lambda, callback, model registration) and records lineage"
  - "Parameters make one definition reusable; property files expose evaluation metrics to condition steps"
  - "Step caching skips unchanged steps, selective execution reruns a chosen subset, and retry policies absorb transient and capacity errors"
  - "Register candidates as PendingManualApproval and let the approval event start deployment"
  - "EventBridge schedules and rules can start a pipeline directly and pass its parameters"
pretest: [mo-pipelines-fit, mo-condition-step]
---

Notebooks are where models are born; pipelines are how they are rebuilt. **SageMaker
Pipelines** turns the steps from data preparation to model registration into a serverless
graph that runs the same way every time, records what it produced, and can start on a schedule
or an event.

## Anatomy of a training pipeline

```mermaid
flowchart LR
  P[Processing<br/>split and features] --> T[Training]
  T --> E[Processing<br/>evaluation report]
  E --> C{Condition<br/>AUC at least MinAuc?}
  C -- yes --> R[Register model<br/>PendingManualApproval]
  C -- no --> F[Fail step<br/>QualityGateFailed]
```

| Step type | What it does |
|---|---|
| Processing | Runs a processing job: data preparation, evaluation, custom quality or bias checks |
| Training, Tuning | Runs a training job or an automatic model tuning job |
| Model | Creates a SageMaker AI model or registers a model package version |
| Transform | Runs batch transform |
| Condition | Branches by comparing step properties and parameters |
| Fail | Stops the execution with a clear error message |
| Lambda | Short custom logic (up to 15 minutes) |
| Callback | Waits for an external system that returns a token through SQS |
| EMR, notebook job, Python functions marked with `@step` | Spark jobs, notebooks and plain Python as steps |
| Quality check, Clarify check | Built-in baselines and drift or bias checks, built on Model Monitor and Clarify, which stopped accepting new customers in July 2026 |

Steps are connected by **data dependencies**: the training step uses the processing step's
output location, the registration step uses the training step's model artifact. Those
references define the graph; explicit dependencies order steps that share no data.

## Reuse, speed and resilience

- **Parameters** (strings, integers, floats, booleans) such as the input data location, the
  instance type or the minimum AUC are supplied per execution.
- **Step caching** reuses the result of a previous successful run when a step's arguments are
  unchanged, within an expiry period you set.
- **Selective execution** reruns a subset of steps and reuses the outputs of the rest from a
  reference execution, which is useful after fixing one step.
- **Retry policies** retry steps on throttling, service faults or capacity errors, with backoff.
- **Parallelism settings** cap how many steps run at once, and **local mode** runs a pipeline on
  your machine for quick tests.
- Executions can log to a named **MLflow** experiment, connecting runs with their metrics.

```question
id: mo-q-retry-capacity
prompt: A nightly pipeline's GPU training step sometimes fails with insufficient capacity errors, and someone reruns it manually each morning. Which pipeline feature removes the manual work?
choices:
  - text: A retry policy on the training step for capacity errors, with backoff and a maximum number of attempts
    correct: true
  - text: Step caching
    why: Caching reuses successful results; it doesn't retry failures.
  - text: A condition step
  - text: A larger maximum runtime for the training job
explanation: Retry policies handle transient failures such as capacity shortages inside the pipeline, so the run completes without intervention.
```

## The quality gate

The evaluation step writes a report such as `evaluation.json`. Declared as a **property file**,
its values become readable by later steps, so a condition step can compare
`metrics.auc` with the `MinAuc` parameter. The fail step stops the run with a message that
appears in the execution history and in EventBridge events.

A fixed threshold is only half a gate. Also compare the candidate with the **current production
model** on the same holdout data, and attach both results to the model package, so reviewers
see whether the new version is actually better.

```question
id: mo-q-champion
prompt: A pipeline registers any model with AUC of at least 0.80. Production runs a model with AUC 0.88, and a new candidate with AUC 0.83 passed the gate. What is the better gate?
choices:
  - text: Evaluate the candidate and the production model on the same holdout data and require the candidate to be at least as good, in addition to the minimum threshold
    correct: true
  - text: Lower the threshold to 0.75 to avoid failed runs
  - text: Remove the gate and rely on manual approval only
    why: Reviewers then see no automated comparison and approvals become a formality.
  - text: Compare training loss instead of AUC
    why: Training loss measures fit to training data, not generalization.
explanation: Champion-challenger comparisons stop regressions that still clear an absolute threshold.
```

## Registering and approving

Registered versions live in a **model package group**, one per use case. Each version records
the image, artifact, metrics, an optional model card and an approval status:
`PendingManualApproval`, `Approved` or `Rejected`. Status changes emit EventBridge events
(detail type "SageMaker Model Package State Change"), so an approval can start a deployment
pipeline without anyone polling. A resource policy on the group shares it with deployment
accounts.

Together with pipeline executions, the registry gives **lineage**: which data, code, image and
parameters produced each version, which matters for audits and debugging.

## Starting pipelines

| Trigger | How |
|---|---|
| Schedule | EventBridge Scheduler or a scheduled rule with the pipeline as the target |
| New data | An EventBridge rule on S3 object events for the data prefix |
| Drift or quality alarm | An EventBridge rule on the CloudWatch alarm state change (module 13) |
| Code change | A CI/CD pipeline that updates the pipeline definition, then starts it |

```python
import boto3

sm = boto3.client("sagemaker")
sm.start_pipeline_execution(
    PipelineName="churn-training",
    PipelineExecutionDisplayName="monthly-2026-12",
    PipelineParameters=[
        {"Name": "InputDataUrl", "Value": "s3://ml-data/churn/2026-12-01/"},
        {"Name": "MinAuc", "Value": "0.85"},
    ],
)
```

```card
id: mo-c-pipeline-steps
front: Which SageMaker Pipelines steps build a gated training pipeline?
back: Processing (prepare data), Training or Tuning, Processing (evaluate and write a report as a property file), Condition (compare metrics with parameters), then Model registration if true or Fail if false.
```

```card
id: mo-c-caching-selective
front: Step caching or selective execution?
back: Caching automatically reuses a step's earlier successful result when its arguments haven't changed. Selective execution is a deliberate rerun of chosen steps that reuses the outputs of the other steps from a reference execution.
```

```reflect
prompt: "Sketch a weekly retraining pipeline for a fraud model whose training data arrives in S3 every Sunday night. Which steps, parameters, gates and triggers would you use?"
answer: "Trigger: an EventBridge rule on the Sunday data landing (or a Monday 02:00 schedule) that passes the data prefix as a parameter. Steps: a processing step for validation and features (failing on schema or completeness problems), a training step with a retry policy for capacity errors, an evaluation step that scores the candidate and the production model on the same holdout and writes a property file, a condition step that requires a minimum recall at the agreed precision and no regression against production, then registration as PendingManualApproval with metrics attached, or a fail step with a clear message. Caching keeps unchanged preprocessing fast when the run is repeated."
```
