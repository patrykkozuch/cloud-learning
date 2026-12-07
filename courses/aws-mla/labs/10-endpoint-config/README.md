# Endpoint configurations for every traffic pattern

The churn model now has two versions: **v1** in production and **v2**, which looked better
offline. The platform team hosts models with Terraform and asks you for four things:

| Need | SageMaker AI option |
| --- | --- |
| Test v2 on real traffic without betting everything on it | A real-time endpoint with two **weighted production variants** |
| Feed Model Monitor with real requests | **Data capture** on that endpoint |
| An internal dashboard that calls the model a few times an hour | **Serverless inference** |
| Nightly portfolio scoring with large payloads and minutes of processing | **Asynchronous inference** with results in S3 and SNS notifications |

And the production endpoint must **scale** with demand.

```mermaid
flowchart LR
  A[Applications] --> E[Endpoint churn]
  E -->|90%| C[champion: v1<br/>2-6 instances, auto scaling]
  E -->|10%| H[challenger: v2]
  E -.->|20% captured| S3[(S3 data-capture/)]
```

Complete the **TODOs** in `main.tf`:

1. **Challenger** - a second variant serving v2 with 10% of the traffic.
2. **Data capture** - 20% of requests and responses to S3.
3. **Serverless** - 2048 MB and up to 10 concurrent requests instead of an instance.
4. **Asynchronous** - an `async_inference_config` with an S3 output path, SNS notifications and
   a limit of 4 concurrent invocations per instance.
5. **Auto scaling** - 2 to 6 instances, with a target tracking policy on
   `SageMakerVariantInvocationsPerInstance`.

Then **Init**, **Apply** and **Run checks**.

:::note What the emulator does and doesn't do
The emulator stores SageMaker AI models and endpoint configurations, but it can't run endpoints
(they need the model container), and it doesn't keep data capture or asynchronous settings. So
the endpoint, its auto scaling, the asynchronous configuration and data capture sit behind the
variable `deploy_to_aws`, which stays false in the lab. Three checks run
`terraform plan -var deploy_to_aws=true` and inspect what Terraform **would** create in AWS. In
an AWS account you would apply with `-var deploy_to_aws=true`.
:::

:::tip Exam angle
Real-time for low latency and steady traffic; serverless for intermittent traffic that tolerates
cold starts; asynchronous for large payloads (up to 1 GB) and long processing (up to an hour),
with scale to zero; batch transform for whole datasets offline. Target tracking on
`InvocationsPerInstance` is the default scaling choice; a production variant needs at least two
instances for high availability.
:::

**Explore:** to shift more traffic to the challenger without redeploying, AWS has
`UpdateEndpointWeightsAndCapacities`; for safer releases, deployment guardrails do blue/green
updates with canary or linear traffic shifting and automatic rollback on CloudWatch alarms.
