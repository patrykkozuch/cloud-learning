# A release gate with CloudFormation and Step Functions

When the churn training pipeline finishes, it publishes a **Model evaluated** event to
EventBridge with the new version's metrics. The MLOps team wants a **release gate**: a model
reaches the deployment queue, where an engineer approves the rollout, only if its AUC is at
least 0.85 **and** its recall at least 0.80. Everything is defined in CloudFormation, split in
two stacks: shared resources that several teams use, and the gate that imports them.

```mermaid
flowchart LR
  P[Training pipeline] -->|Model evaluated| EB[EventBridge rule<br/>churn only, InputPath $.detail]
  EB --> SF{Step Functions<br/>CheckQuality}
  SF -->|AUC >= 0.85 and recall >= 0.80| Q[SQS: model-deployment-requests<br/>from the shared stack]
  SF -->|otherwise| F[Fail: QualityGateFailed]
```

Complete the **TODOs**:

1. **`shared.yaml`** - export the queue's URL and ARN.
2. **`quality-gate.yaml`, `GateRole`** - only `sqs:SendMessage`, only on the imported queue.
3. **`CheckQuality`** - both thresholds, with an `And` condition.
4. **`RequestDeployment`** - retry transient failures with backoff, and catch the rest into a
   `DeploymentRequestFailed` Fail state.
5. **`ModelEvaluatedRule`** - match only the churn team's evaluations, and pass only the
   event's `detail` to the state machine.

Click **Deploy shared stack**, then **Deploy quality gate** (redeploy after each change). Send
the sample events and look at **List executions** and **Read deployment queue**: the good churn
model is queued, the low-recall one fails with `QualityGateFailed`, and the fraud team's event
is ignored.

:::note What the emulator does and doesn't do
CloudFormation, Step Functions, EventBridge, SQS and IAM all run in the emulator, and the state
machine really executes. The emulator doesn't enforce IAM permissions, so the role check reads
the policy instead of testing it. In AWS, SageMaker Pipelines can publish similar events itself,
and a model registry approval (`ModelPackage` status) often replaces the queue.
:::

:::tip Exam angle
Exports and `Fn::ImportValue` share values between stacks, and an export can't be deleted while
a stack imports it. Step Functions: Choice for branching, Retry with `BackoffRate` for transient
errors, Catch to route failures, Fail states for named errors that alarms can match. EventBridge
rules filter on event content, and `InputPath` or an input transformer shapes what the target
receives.
:::

**Explore:** try to delete the shared stack while the gate stack exists. Then change the AUC
threshold and redeploy: look at the change set CloudFormation creates (`aws cloudformation
deploy --no-execute-changeset`).
