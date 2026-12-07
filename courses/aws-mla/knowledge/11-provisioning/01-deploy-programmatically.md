---
title: Deploying with the SDKs and the CLI
minutes: 25
objectives:
  - Deploy a model to an endpoint with boto3 and the AWS CLI, and wait for it correctly
  - Update a live endpoint safely and deploy approved versions from Model Registry
  - Build, store and reference OCI container images in Amazon ECR
  - Script Bedrock deployments such as custom model deployments and Provisioned Throughput
key_points:
  - "Three resources: a model (image, artifact, role), an endpoint configuration (variants, instance type and count) and an endpoint that runs one configuration"
  - "Endpoint configurations are immutable: create a new one and call UpdateEndpoint, which shifts traffic blue/green while the endpoint keeps serving"
  - "Use waiters such as endpoint_in_service instead of fixed sleeps, and tag every resource for cost and ownership"
  - "Inference images are OCI images in Amazon ECR (or, for real-time inference, a private registry reached through your VPC); pin them by digest and scan them"
  - "Deploy an approved Model Registry version by referencing its model package ARN"
pretest: [pv-deploy-sequence, pv-update-endpoint]
labs: [endpoint-config]
---

Clicking through the console is fine once. Deployments that happen every week, in several
accounts, need code: **boto3** in Lambda functions and pipeline steps, the **AWS CLI** in CI
scripts, the **SageMaker Python SDK** (its `ModelBuilder` packages a model and picks a serving
image for you), or infrastructure as code, covered in lesson 3.

## Three resources

```mermaid
flowchart LR
  IMG[(Image in ECR)] --> M[Model]
  ART[(model.tar.gz in S3)] --> M
  ROLE[Execution role] --> M
  M --> EC[Endpoint configuration<br/>variants, instance type, count]
  EC --> E[Endpoint<br/>HTTPS invocations]
```

| Resource | Holds | Changeable? |
|---|---|---|
| **Model** | Image URI, artifact location, environment variables, execution role, VPC settings | No: create a new model for a new version |
| **Endpoint configuration** | Production variants (model, instance type and count, weight), serverless or async settings, data capture, KMS key | No: create a new configuration |
| **Endpoint** | The running fleet for one configuration | Yes: `UpdateEndpoint` points it at a new configuration |

## A boto3 deployment

```python
import boto3

sm = boto3.client("sagemaker")

sm.create_model(
    ModelName="churn-v8",
    ExecutionRoleArn=role_arn,  # lets SageMaker AI read the artifact and write logs
    PrimaryContainer={
        "Image": image_uri,  # for example the prebuilt XGBoost image for the Region
        "ModelDataUrl": "s3://ml-models/churn/v8/model.tar.gz",
    },
    Tags=[{"Key": "project", "Value": "churn"}],
)
sm.create_endpoint_config(
    EndpointConfigName="churn-v8",
    ProductionVariants=[{
        "VariantName": "AllTraffic",
        "ModelName": "churn-v8",
        "InstanceType": "ml.c6i.large",
        "InitialInstanceCount": 2,  # two or more instances are spread across Availability Zones
    }],
)
sm.create_endpoint(EndpointName="churn", EndpointConfigName="churn-v8")
sm.get_waiter("endpoint_in_service").wait(EndpointName="churn")
```

The same steps in a CI script, for a new version of an existing endpoint:

```bash
aws sagemaker create-endpoint-config --endpoint-config-name churn-v9 \
  --production-variants VariantName=AllTraffic,ModelName=churn-v9,InstanceType=ml.c6i.large,InitialInstanceCount=2
aws sagemaker update-endpoint --endpoint-name churn --endpoint-config-name churn-v9
aws sagemaker wait endpoint-in-service --endpoint-name churn
```

## Updating a live endpoint

`UpdateEndpoint` builds a new fleet for the new configuration, shifts traffic to it and then
removes the old fleet. The endpoint stays `InService` for callers throughout. A
**deployment configuration** controls how traffic moves:

- **Blue/green** with all-at-once, **canary** or **linear** traffic shifting, plus CloudWatch
  alarms that trigger an **automatic rollback**.
- **Rolling** updates that replace instances in batches, which avoids doubling a large GPU
  fleet during the update.

`UpdateEndpointWeightsAndCapacities` is different: it only changes the weights or instance
counts of the variants already in the configuration. Module 12 covers deployment strategies in
depth.

```question
id: pv-q-failed-update
prompt: During UpdateEndpoint, the new model's container fails its health checks. What happens to the traffic?
choices:
  - text: The update fails and the endpoint keeps serving with the previous configuration
    correct: true
  - text: The endpoint stops serving until someone fixes the container
    why: The old fleet is removed only after the new one is healthy.
  - text: Traffic is split evenly between the old and new containers
  - text: SageMaker AI deletes the endpoint
explanation: Blue/green updates keep the old fleet until the new one is ready; a failed update leaves the endpoint on its previous configuration with a failure reason.
```

Keep the previous model and endpoint configuration after a release. Rolling back is then one
`UpdateEndpoint` call that points back to them.

## Deploying from Model Registry

A **model package** in SageMaker Model Registry already records the image, artifact and
environment of a version, together with its approval status. A deployment step can reference it
directly:

```python
sm.create_model(
    ModelName="churn-v9",
    ExecutionRoleArn=role_arn,
    Containers=[{"ModelPackageName": model_package_arn}],  # an Approved version
)
```

An EventBridge rule on the model package state change event can start this deployment when a
reviewer approves a version.

## Container images

SageMaker AI runs **OCI images** (the format that Docker, Finch and other builders produce).
They live in **Amazon ECR** private repositories:

| ECR feature | Why it matters for ML |
|---|---|
| Image digests and **tag immutability** | The image you tested is the image you deploy |
| **Scanning** on push, with enhanced scanning by Amazon Inspector | Finds vulnerable packages in large framework images |
| **Lifecycle policies** | Expire old training and inference images that cost storage |
| **Replication** across Regions and accounts | Multi-Region endpoints and shared tooling accounts |
| **Pull-through cache** | Mirrors public base images into your registry |
| Repository policies | Cross-account pulls, together with permissions on the pulling role |

Images must match the hardware: arm64 builds for Graviton, Neuron-compiled models for
Inferentia. For real-time inference, an image can also come from a private registry that the
model reaches through its VPC configuration. To shorten scale-out, SageMaker AI can pre-pull
images onto new instances (container caching, 2026).

```question
id: pv-q-multi-az
prompt: A production endpoint must keep serving if one Availability Zone fails. What is the simplest configuration choice?
choices:
  - text: Run at least two instances in the production variant, so SageMaker AI spreads them across Availability Zones
    correct: true
  - text: Run one large instance
    why: A single instance lives in one Availability Zone.
  - text: Create a second endpoint configuration
  - text: Turn on data capture
explanation: SageMaker AI distributes an endpoint's instances across Availability Zones; with a VPC, give it subnets in several zones.
```

## Scripting Bedrock deployments

The same pattern applies to Bedrock resources:

| Task | API | Then |
|---|---|---|
| Serve a supported customized model per token | `create_custom_model_deployment(modelDeploymentName, modelArn)` | Call Converse with the deployment ARN as `modelId` |
| Buy reserved model units | `create_provisioned_model_throughput(modelUnits, provisionedModelName, modelId, commitmentDuration)` | Poll until `InService`; omit the commitment for no-commitment hourly billing |
| Track usage per application | `create_inference_profile(inferenceProfileName, modelSource, tags)` | Invoke through the profile ARN |
| Import an open-weight model | `create_model_import_job` | Invoke the imported model ARN |

```card
id: pv-c-three-resources
front: What do a SageMaker AI model, endpoint configuration and endpoint each hold?
back: Model - image, artifact, environment, execution role, VPC settings. Endpoint configuration - variants with model, instance type, count and weight, plus serverless, async, data capture and KMS settings. Endpoint - the running fleet for one configuration. Models and configurations are immutable.
```

```card
id: pv-c-update-vs-weights
front: UpdateEndpoint or UpdateEndpointWeightsAndCapacities?
back: UpdateEndpoint switches to a new endpoint configuration (new model, instance type or variants) with blue/green or rolling deployment. UpdateEndpointWeightsAndCapacities only changes traffic weights or instance counts of existing variants.
```

```reflect
prompt: "List the API calls for (1) the first deployment of a model, (2) releasing version 2, and (3) rolling back to version 1 after a bad release."
answer: "(1) create_model, create_endpoint_config, create_endpoint, then the endpoint_in_service waiter. (2) create_model and create_endpoint_config for version 2, update_endpoint (ideally with a canary deployment configuration and rollback alarms), then the waiter. (3) update_endpoint back to the version 1 endpoint configuration, which still exists because you kept it, then the waiter. With alarm-based auto rollback, step 3 can happen automatically."
```
