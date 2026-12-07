---
title: Step Functions, Airflow and other orchestrators
minutes: 20
objectives:
  - Compare SageMaker Pipelines, Step Functions, Amazon MWAA, AWS Batch and EventBridge for ML workflows
  - Build a Step Functions quality gate with service integrations, choices, retries and error handling
  - Start workflows from filtered events and shape the data passed to them
  - Combine orchestrators so each does what it is best at
key_points:
  - "SageMaker Pipelines for ML-centric workflows with lineage; Step Functions for workflows across many AWS services; MWAA for teams that already use Airflow; AWS Batch for large numbers of container jobs"
  - "Step Functions integration patterns: request-response, .sync to wait for a job, and .waitForTaskToken for callbacks such as human approval"
  - "Choice states branch on values; Retry and Catch handle errors; Fail states end runs with a named error"
  - "EventBridge rules filter events by content, including numeric ranges, and InputPath or input transformers shape what the target receives"
  - "A common pattern: an outer workflow runs the business process and starts a SageMaker pipeline for the ML part"
pretest: [mo-step-functions, mo-sfn-sync]
labs: [stacks-quality-gate]
---

SageMaker Pipelines is not the only way to orchestrate ML. Many workflows mix ML with data
engineering, approvals and business systems, and the right orchestrator depends on that mix and
on the team's existing tools.

| Orchestrator | Strengths | Choose when |
|---|---|---|
| **SageMaker Pipelines** | Native ML steps, lineage, caching, Model Registry | The workflow is mostly SageMaker AI jobs |
| **AWS Step Functions** | Integrations with hundreds of AWS services, visual workflows, callbacks; Standard workflows run up to a year, Express workflows up to five minutes | ML mixed with other services, approvals and business logic |
| **Amazon MWAA** | Managed Apache Airflow, provisioned or serverless; Python DAGs with operators for SageMaker AI | The team already writes Airflow DAGs |
| **AWS Batch** | Job queues, priorities, Spot, array jobs for containers | Many independent offline jobs, such as nightly scoring |
| **Amazon EventBridge** | Event routing with filters, and schedules | Starting workflows, not defining their steps |
| Kubeflow Pipelines on Amazon EKS | Kubernetes-native ML workflows | Teams standardized on Kubernetes |

## Step Functions integration patterns

| Pattern | Resource suffix | Behavior |
|---|---|---|
| Request-response | none | Start the action and move on |
| Run a job | `.sync` | Start a training, processing or transform job and wait until it finishes |
| Wait for callback | `.waitForTaskToken` | Pass a token to someone (an approver, an external system) and wait until it is returned |

```question
id: mo-q-approval-wait
prompt: A release workflow must wait up to three days for a risk officer to approve a model. Which Step Functions setup fits?
choices:
  - text: A Standard workflow with a .waitForTaskToken task that sends the token to the approver and resumes when it is returned
    correct: true
  - text: An Express workflow with a Wait state
    why: Express workflows run for at most five minutes.
  - text: A Lambda function that polls for approval for three days
    why: Lambda functions time out after 15 minutes.
  - text: A Choice state that loops every second
explanation: Callback tasks pause the execution at no compute cost until the token is returned with success or failure.
```

## A quality gate as a state machine

This Amazon States Language definition evaluates a candidate, then either queues a deployment
request or fails with a named error. The queue URL is substituted when the stack is deployed.

```json
{
  "StartAt": "Evaluate",
  "States": {
    "Evaluate": {
      "Type": "Task",
      "Resource": "arn:aws:states:::lambda:invoke",
      "Parameters": {"FunctionName": "evaluate-candidate", "Payload.$": "$"},
      "ResultSelector": {"auc.$": "$.Payload.auc"},
      "ResultPath": "$.metrics",
      "Retry": [{"ErrorEquals": ["Lambda.TooManyRequestsException"], "IntervalSeconds": 2, "MaxAttempts": 3, "BackoffRate": 2.0}],
      "Next": "CheckQuality"
    },
    "CheckQuality": {
      "Type": "Choice",
      "Choices": [{"Variable": "$.metrics.auc", "NumericGreaterThanEquals": 0.85, "Next": "RequestDeployment"}],
      "Default": "QualityGateFailed"
    },
    "RequestDeployment": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sqs:sendMessage",
      "Parameters": {"QueueUrl": "${DeploymentQueueUrl}", "MessageBody.$": "$"},
      "End": true
    },
    "QualityGateFailed": {"Type": "Fail", "Error": "QualityGateFailed", "Cause": "AUC below the release threshold"}
  }
}
```

- `ResultSelector` keeps only the needed fields and `ResultPath` adds them to the input instead
  of replacing it.
- `Retry` handles transient errors with backoff; `Catch` (not shown) routes other errors to a
  notification state.
- The `Fail` state's error name appears in the execution history and in EventBridge events,
  which makes failed gates easy to alarm on.

## Starting workflows from events

An EventBridge rule can start a state machine or a SageMaker pipeline when an event matches its
pattern. Content filters include prefixes, lists and **numeric ranges**:

```json
{
  "source": ["ml.monitoring"],
  "detail-type": ["DriftReport"],
  "detail": {"psi": [{"numeric": [">", 0.2]}]}
}
```

On the target, `InputPath` (for example `$.detail`) or an input transformer passes only the part
of the event that the workflow expects.

```question
id: mo-q-input-path
prompt: An EventBridge rule starts a state machine with the full event, but the workflow's first state expects the fields inside the event's detail object. What is the simplest fix?
choices:
  - text: Set InputPath to $.detail on the rule's target
    correct: true
  - text: Rewrite every state to read $.detail
  - text: Add a Lambda function that strips the envelope
    why: That works, but adds code and cost for something the target settings do.
  - text: Change the event source
explanation: Target input settings select or reshape the event before the target receives it.
```

## Combining orchestrators

A frequent design uses each tool for its strength: an outer Step Functions or Airflow workflow
runs the business process (wait for data, run a Glue job, start a SageMaker pipeline, request
approval, notify downstream systems), and the SageMaker pipeline handles the ML steps with
lineage. Pipelines publish execution status changes to EventBridge, so the outer workflow can
react when a run succeeds or fails.

```card
id: mo-c-orchestrator-choice
front: SageMaker Pipelines, Step Functions, MWAA or AWS Batch?
back: Pipelines - mostly SageMaker AI steps, with lineage and registry. Step Functions - workflows across many AWS services, approvals and business logic. MWAA - teams already using Airflow DAGs. Batch - large numbers of independent container jobs with queues and Spot.
```

```card
id: mo-c-sfn-patterns
front: What do the Step Functions integration patterns do?
back: Request-response starts an action and continues. .sync starts a job (such as createTrainingJob.sync) and waits for it to finish. .waitForTaskToken hands out a token and waits until someone returns it, for example after a human approval.
```

```reflect
prompt: "Your company's data platform team runs everything in Airflow, while the ML team uses SageMaker Pipelines. How would you connect nightly data preparation, model retraining and a release approval without duplicating logic?"
answer: "Keep data preparation in the existing Airflow DAGs on MWAA. At the end of the DAG, an operator starts the SageMaker pipeline with the new data location as a parameter, so retraining, evaluation and registration keep their lineage in SageMaker AI. The pipeline registers candidates as PendingManualApproval; the approval event in EventBridge starts the deployment workflow. Pipeline status events can notify the data team when a run fails."
```
