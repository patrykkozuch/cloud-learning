---
title: How SageMaker AI runs your code
minutes: 25
objectives:
  - Describe what happens when SageMaker AI runs a training job, from API call to model artifact
  - Use the /opt/ml directory layout and SM_ environment variables in a training script
  - Explain the execution role, its trust policy and iam:PassRole
  - Compare built-in algorithms, script mode, extended containers and bring-your-own containers
key_points:
  - "A training job is an API call: image, execution role, S3 input channels, S3 output path, instance type and count, and a stopping condition"
  - "Inside the container: channels in /opt/ml/input/data/<channel>, hyperparameters as CLI arguments, the model written to /opt/ml/model (SM_MODEL_DIR)"
  - "SageMaker uploads /opt/ml/model as model.tar.gz to the output path and releases the instances"
  - "The job runs as its execution role, which trusts sagemaker.amazonaws.com; the caller needs iam:PassRole to hand it over"
  - "Inference containers answer GET /ping and POST /invocations on port 8080; the model artifact is unpacked into /opt/ml/model"
pretest: [fnd-model-dir, fnd-execution-role]
labs: [script-mode-training]
---

Almost everything SageMaker AI does follows one pattern: you describe a **job** through an API
call, SageMaker AI starts instances, runs a **container** on them with your data mounted in a
known place, collects the outputs into Amazon S3, and shuts the instances down. Learn the
pattern once and training jobs, processing jobs, batch transform and endpoints all make sense.

## A training job, step by step

```mermaid
sequenceDiagram
  participant You as You (SDK, boto3, pipeline)
  participant SM as SageMaker AI
  participant ECR as Amazon ECR
  participant S3 as Amazon S3
  You->>SM: CreateTrainingJob (image, role, channels, output path, instances)
  SM->>SM: Assume the execution role
  SM->>ECR: Pull the training image
  SM->>S3: Download each input channel (File mode)
  SM->>SM: Run the container on the instances
  Note over SM: Logs to CloudWatch Logs,<br/>metrics parsed from logs
  SM->>S3: Upload /opt/ml/model as model.tar.gz
  SM->>SM: Release the instances
```

The request names everything the job needs. With boto3 it looks like this:

```python
import boto3

sm = boto3.client("sagemaker")
sm.create_training_job(
    TrainingJobName="churn-xgb-2026-12-07-01",
    AlgorithmSpecification={
        "TrainingImage": "683313688378.dkr.ecr.us-east-1.amazonaws.com/sagemaker-xgboost:1.7-1",
        "TrainingInputMode": "File",
    },
    RoleArn="arn:aws:iam::111122223333:role/ChurnTrainingRole",
    InputDataConfig=[
        {"ChannelName": "train", "ContentType": "text/csv",
         "DataSource": {"S3DataSource": {"S3DataType": "S3Prefix",
                                         "S3Uri": "s3://ml-data/churn/train/"}}},
        {"ChannelName": "validation", "ContentType": "text/csv",
         "DataSource": {"S3DataSource": {"S3DataType": "S3Prefix",
                                         "S3Uri": "s3://ml-data/churn/validation/"}}},
    ],
    OutputDataConfig={"S3OutputPath": "s3://ml-artifacts/churn/"},
    ResourceConfig={"InstanceType": "ml.m5.xlarge", "InstanceCount": 1, "VolumeSizeInGB": 30},
    StoppingCondition={"MaxRuntimeInSeconds": 3600},
    HyperParameters={"objective": "binary:logistic", "num_round": "200", "eta": "0.1"},
)
```

Note that hyperparameter values are **strings** in the API. The SageMaker Python SDK builds the
same call from an `Estimator` (or the newer `ModelTrainer`) and `fit()`; SageMaker Pipelines
builds it from a `TrainingStep`. Whatever the tool, the job is the same.

## Inside the container

SageMaker AI maps everything to a fixed directory layout, so the same image works for any job:

```
/opt/ml/
├── input/
│   ├── config/
│   │   ├── hyperparameters.json    the job's hyperparameters
│   │   └── resourceconfig.json     hosts in the cluster, current host
│   └── data/
│       ├── train/                  one folder per input channel
│       └── validation/
├── model/                          write the trained model here → model.tar.gz
├── output/
│   ├── data/                       other outputs → output.tar.gz
│   └── failure                     write the reason here if training fails
└── checkpoints/                    (optional) synced with S3 for Spot training
```

Script-mode containers also expose the paths as environment variables, so a script never hard-codes them:

| Variable | Value |
|---|---|
| `SM_MODEL_DIR` | `/opt/ml/model` |
| `SM_CHANNEL_TRAIN`, `SM_CHANNEL_VALIDATION`, … | `/opt/ml/input/data/<channel>` |
| `SM_OUTPUT_DATA_DIR` | `/opt/ml/output/data` |
| `SM_HPS` | All hyperparameters as JSON |
| `SM_HOSTS`, `SM_CURRENT_HOST` | Cluster members, for distributed training |
| `SM_NUM_GPUS`, `SM_NUM_CPUS` | Resources on this instance |

Hyperparameters also arrive as **command-line arguments** (`--eta 0.1 --num_round 200`), so a
typical script starts with `argparse`:

```python
import argparse, os

parser = argparse.ArgumentParser()
parser.add_argument("--epochs", type=int, default=10)
parser.add_argument("--learning-rate", type=float, default=0.1)
parser.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
parser.add_argument("--train", default=os.environ.get("SM_CHANNEL_TRAIN"))
args = parser.parse_args()
```

**Metrics** reach CloudWatch through the logs: the job's metric definitions are regular
expressions that SageMaker applies to everything the script prints. A line such as
`validation:auc=0.912` matched by `validation:auc=([0-9.]+)` becomes a metric you can chart,
alarm on and use as the objective of hyperparameter tuning.

```question
id: fnd-q-metric-regex
prompt: A script-mode training script prints `epoch=7 val_loss=0.4183` every epoch, but no metrics appear for the job in CloudWatch. What is missing?
choices:
  - text: A metric definition whose regular expression matches the printed line, such as `val_loss=([0-9\.]+)`
    correct: true
  - text: A CloudWatch agent installed in the training container
    why: SageMaker collects logs and parses metrics itself; no agent is needed.
  - text: The `cloudwatch:PutMetricData` permission for the person who started the job
    why: SageMaker publishes the metrics; the caller's permissions do not matter here.
  - text: A larger instance type
explanation: SageMaker AI extracts training metrics by applying the job's metric definitions (name plus regex) to the container's logs. Built-in algorithms come with their metric definitions already set.
```

## Roles: who the job runs as

The job does not use your credentials. It assumes the **execution role** you pass in
`RoleArn`, and uses that role to pull the image from ECR, read the input channels, write the
artifact, use KMS keys and send logs. Two policies make this work:

- The role's **trust policy** allows the service principal `sagemaker.amazonaws.com` to assume it.
- The caller needs **`iam:PassRole`** on the role. Without that check, anyone allowed to create
  jobs could hand SageMaker a role more powerful than their own.

```json
{
  "Effect": "Allow",
  "Action": "iam:PassRole",
  "Resource": "arn:aws:iam::111122223333:role/ChurnTrainingRole",
  "Condition": {"StringEquals": {"iam:PassedToService": "sagemaker.amazonaws.com"}}
}
```

When a job fails with *AccessDenied*, look at the execution role first, not at the person who
started the job. The security module covers least-privilege roles in depth.

```card
id: fnd-c-execution-role
front: Whose permissions does a SageMaker AI job use to read S3, pull images and write the model?
back: Its execution role (RoleArn). The role trusts sagemaker.amazonaws.com, and the caller needs iam:PassRole on it.
```

## Four ways to bring your code

| Option | You provide | Use it when |
|---|---|---|
| **Built-in algorithm** | Data in the expected format and hyperparameters | A built-in algorithm (XGBoost, Linear Learner, K-Means, DeepAR, ...) fits the problem |
| **Script mode** | A training script for a prebuilt framework container (PyTorch, TensorFlow, scikit-learn, XGBoost, Hugging Face) plus `requirements.txt` | Custom model code in a supported framework: the most common choice |
| **Extend a prebuilt container** | A Dockerfile `FROM` an AWS Deep Learning Container | You need extra system libraries or a different setup |
| **Bring your own container (BYOC)** | An image that follows the SageMaker contract | Unsupported framework or language, or full control |

A BYOC training image runs your training command and follows the `/opt/ml` layout. A BYOC
inference image runs a web server that answers `GET /ping` (health check) and
`POST /invocations` (predictions) on **port 8080**; SageMaker unpacks `model.tar.gz` into
`/opt/ml/model` before starting it.

## The same pattern everywhere

| Job | Inputs | Outputs |
|---|---|---|
| Processing job | S3 → `/opt/ml/processing/input/...` | `/opt/ml/processing/output/...` → S3 |
| Training job | S3 → `/opt/ml/input/data/<channel>` | `/opt/ml/model` → `model.tar.gz` in S3 |
| Batch transform | Model artifact + S3 input files | Predictions as `.out` files in S3 |
| Endpoint | Model artifact unpacked into `/opt/ml/model` | HTTPS responses to `InvokeEndpoint` |

Logs go to CloudWatch Logs under `/aws/sagemaker/TrainingJobs`, `/aws/sagemaker/ProcessingJobs`,
`/aws/sagemaker/TransformJobs` and `/aws/sagemaker/Endpoints/<name>`. For quick iterations the
SageMaker Python SDK also has a **local mode** that runs the same container on your own machine.

:::note About the labs
The local AWS emulator stores SageMaker models and endpoint configurations but cannot run
training jobs or endpoints. In the script-mode lab you write a training script that follows this
exact contract and run it with the same directory layout and environment variables that
SageMaker AI would provide.
:::

```question
id: fnd-q-processing-paths
prompt: A processing job maps an S3 prefix to the input `/opt/ml/processing/input/raw` and an output from `/opt/ml/processing/output/clean` to `s3://ml-data/clean/`. Where must the script write the cleaned files?
choices:
  - text: "`/opt/ml/processing/output/clean`"
    correct: true
  - text: "`/opt/ml/model`"
    why: That folder belongs to training jobs.
  - text: "Directly to `s3://ml-data/clean/` with boto3"
    why: It would work, but the job's output configuration already uploads that folder for you.
  - text: "`/opt/ml/processing/input/raw`"
explanation: SageMaker downloads inputs to the local paths you map and uploads the output paths to S3 when the script finishes.
```

```reflect
prompt: Explain why a SageMaker AI training script reads its data folder and model folder from environment variables instead of hard-coding paths or S3 URIs.
answer: SageMaker decides where channels are mounted and where the model must be written, and it uploads that folder for you. Reading SM_CHANNEL_* and SM_MODEL_DIR keeps the script portable between local mode, different channel names and SageMaker AI itself, and the job, not the script, decides which S3 locations are used.
```
