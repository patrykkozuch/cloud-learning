---
title: Choosing an inference option
minutes: 30
objectives:
  - Compare SageMaker AI real-time, serverless, asynchronous and batch inference by latency, payload, duration, traffic and cost
  - Create a model, endpoint configuration and endpoint with the API
  - Configure serverless memory and provisioned concurrency, asynchronous output and notifications, and batch transform options
  - Know when Lambda, Amazon ECS or Amazon EKS are better hosts
key_points:
  - "Real-time: persistent instances, millisecond latency, payloads up to 6 MB and 60 seconds; scale with auto scaling"
  - "Serverless: no instances to manage, pay per use, CPU only (up to 6 GB memory), payloads up to 4 MB; cold starts unless provisioned concurrency is set"
  - "Asynchronous: queued requests with payloads up to 1 GB and up to an hour of processing, results in S3, SNS notifications, scale to zero"
  - "Batch transform: score a whole dataset in S3 with no endpoint; filters and JoinSource keep IDs with predictions"
  - "Every deployment is a model (image + artifact + role), an endpoint configuration (variants, instances or serverless settings) and an endpoint"
pretest: [dp-async, dp-batch-transform]
labs: [endpoint-config]
---

Deployment questions on the exam are mostly about fit: given a latency target, a payload size,
a processing time and a traffic pattern, which option works and costs least? Learn the limits
and the decision becomes mechanical.

## The four options

| | Real-time | Serverless | Asynchronous | Batch transform |
|---|---|---|---|---|
| Latency | Milliseconds | Milliseconds when warm; seconds on cold start | Seconds to minutes (queued) | Minutes to hours for the job |
| Payload | Up to 6 MB | Up to 4 MB | Up to 1 GB (input in S3) | Whole dataset in S3; up to 100 MB per mini-batch |
| Processing time per request | Up to 60 s | Up to 60 s | Up to 1 hour | Long-running job |
| Compute | Instances you choose (CPU, GPU, Inferentia) | Memory size 1-6 GB, CPU only | Instances you choose | Instances you choose, only while the job runs |
| Idle cost | Instances run continuously | None | None if scaled to zero | None |
| Typical use | Interactive apps, fraud checks | Intermittent internal tools | Large documents, video, long LLM jobs | Nightly scoring, backfills |

```mermaid
flowchart TD
  Q{Need predictions<br/>for a whole dataset<br/>on a schedule?} -- yes --> B[Batch transform]
  Q -- no --> P{Payload over 6 MB or<br/>processing over 60 s?}
  P -- yes --> A[Asynchronous inference]
  P -- no --> T{Steady traffic or<br/>strict low latency, or GPU?}
  T -- yes --> R[Real-time endpoint]
  T -- no --> S[Serverless inference]
```

## Three API calls to an endpoint

```python
import boto3

sm = boto3.client("sagemaker")

sm.create_model(
    ModelName="churn-xgb-v7",
    ExecutionRoleArn="arn:aws:iam::111122223333:role/SageMakerInferenceRole",
    PrimaryContainer={"Image": XGBOOST_IMAGE_URI,
                      "ModelDataUrl": "s3://ml-models/churn/v7/model.tar.gz"},
)

sm.create_endpoint_config(
    EndpointConfigName="churn-serverless-v7",
    ProductionVariants=[{
        "VariantName": "AllTraffic",
        "ModelName": "churn-xgb-v7",
        "ServerlessConfig": {"MemorySizeInMB": 2048, "MaxConcurrency": 20,
                             "ProvisionedConcurrency": 2},
    }],
)

sm.create_endpoint(EndpointName="churn", EndpointConfigName="churn-serverless-v7")
```

A real-time variant sets `InstanceType` and `InitialInstanceCount` instead of
`ServerlessConfig`. Updating an endpoint means creating a **new** endpoint configuration and
calling `UpdateEndpoint`; SageMaker AI then shifts traffic using the deployment guardrails you
configure (covered in the MLOps module).

```question
id: dp-q-payload
prompt: A document-classification endpoint starts failing for scanned contracts larger than 6 MB, while small documents work. Response time for the large ones is about 40 seconds. What should the team change?
choices:
  - text: Move to asynchronous inference, which accepts payloads up to 1 GB from S3
    correct: true
  - text: Increase the real-time endpoint's instance size
    why: The payload limit applies regardless of instance size.
  - text: Switch to serverless inference
    why: Serverless allows even smaller payloads (4 MB).
  - text: Compress the HTTP response
explanation: Payload size is a hard limit of real-time and serverless inference; asynchronous inference reads the input from S3.
```

## Serverless inference details

- Choose **memory** (1,024 to 6,144 MB); vCPUs scale with it. Pick the smallest size that meets
  latency, and check the `ModelSetupTime` metric for cold starts.
- **MaxConcurrency** caps concurrent invocations per endpoint (requests beyond it are
  throttled).
- **Provisioned concurrency** keeps a number of environments warm for predictable spikes, billed
  while provisioned; it can follow a schedule with Application Auto Scaling.
- Several real-time features are excluded: GPUs, multi-model endpoints, inference pipelines,
  multiple production variants, data capture (so no Model Monitor), VPC configuration and
  network isolation. Check the current list before choosing it for regulated workloads.

```question
id: dp-q-provisioned-concurrency
prompt: A serverless endpoint is idle at night, and every morning at 9:00 the first few hundred requests are slow because of cold starts. What fixes this while keeping serverless?
choices:
  - text: Provisioned concurrency, scheduled to be active during business hours
    correct: true
  - text: A larger MaxConcurrency
    why: MaxConcurrency limits parallel requests; it doesn't keep environments warm.
  - text: Move to batch transform
  - text: Reduce the memory size
    why: Less memory usually makes cold starts and inference slower.
explanation: Provisioned concurrency keeps environments initialized; scheduling it avoids paying for it overnight.
```

## Asynchronous inference details

- Clients put the input in S3 and call `InvokeEndpointAsync` with its location; the response
  contains the output location. Since June 2026, small requests (up to 128,000 bytes) can also
  send the payload inline in the `Body` parameter instead of staging it in S3.
- `AsyncInferenceConfig` sets the S3 output (and failure) paths, optional **SNS topics** for
  success and error notifications, and the maximum concurrent invocations per instance.
- Scale on the `ApproximateBacklogSizePerInstance` metric, with a **minimum of 0** instances to
  stop paying when the queue is empty.

## Batch transform details

| Setting | Purpose |
|---|---|
| `SplitType: Line` with `BatchStrategy: MultiRecord` | Send many records per request, up to `MaxPayloadInMB` |
| `MaxConcurrentTransforms` | Parallel requests per instance |
| `InputFilter` / `OutputFilter` (JSONPath) | Drop columns (such as IDs) before inference, choose output fields |
| `JoinSource: Input` | Append each prediction to its input record |
| Instance count | Parallelism across S3 objects |

Output files land in S3 with an `.out` suffix per input file. Batch transform is also how you
score evaluation sets and backfill predictions.

## Other places to run models

| Host | When |
|---|---|
| AWS Lambda (container images up to 10 GB) | Tiny models in an existing serverless application, low steady traffic |
| Amazon ECS or EKS with AWS Deep Learning Containers | A platform team already runs containers there and wants one operating model |
| Amazon EC2 | Full control, special hardware or software requirements |

SageMaker AI adds what you would otherwise build: managed scaling, variants, data capture, model
monitoring hooks, deployment guardrails and integration with the Model Registry.

```card
id: dp-c-inference-limits
front: What are the payload and time limits of SageMaker AI inference options?
back: Real-time up to 6 MB and 60 s; serverless up to 4 MB and 60 s (CPU only); asynchronous up to 1 GB and 1 hour; batch transform processes whole S3 datasets with up to 100 MB per mini-batch.
```

```card
id: dp-c-async-features
front: Which features make asynchronous inference fit large, slow requests?
back: Input and output in S3, an internal queue, SNS notifications for success and failure, processing up to an hour, and auto scaling down to zero instances.
```

:::note
The emulator can create SageMaker AI models and endpoint configurations but can't run
endpoints. The **endpoint-config** lab builds the model, a real-time configuration with two
weighted variants, a serverless configuration and auto scaling in Terraform, and checks them
through the API.
:::

```reflect
prompt: "Pick an inference option for each: (1) a recommendation widget called 300 times per second; (2) monthly re-scoring of 80 million insurance policies; (3) transcribing and summarizing 2-hour board meeting recordings on demand; (4) an HR chatbot's intent classifier used 50 times a day."
answer: "(1) Real-time endpoint with auto scaling (consistent low latency at steady load). (2) Batch transform from S3 (no endpoint between runs). (3) Asynchronous inference (large audio payloads, long processing, SNS notification, scale to zero). (4) Serverless inference (intermittent traffic, small CPU model, tolerate cold starts)."
```
