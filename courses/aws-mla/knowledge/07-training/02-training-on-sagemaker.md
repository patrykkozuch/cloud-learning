---
title: Script-mode training on SageMaker AI
minutes: 30
objectives:
  - Write a training script that follows the SageMaker AI contract for data, hyperparameters, metrics, checkpoints and model output
  - Launch it with the SageMaker Python SDK (ModelTrainer) or the CreateTrainingJob API
  - Choose File, FastFile or Pipe input mode
  - Cut cost and waiting time with managed spot training, checkpoints, warm pools and local mode
key_points:
  - "Script mode runs your code in an AWS framework container (PyTorch, TensorFlow, scikit-learn, XGBoost, Hugging Face); requirements.txt adds packages"
  - "The script reads channels from SM_CHANNEL_<NAME>, hyperparameters from command-line arguments, writes the model to SM_MODEL_DIR and checkpoints to /opt/ml/checkpoints"
  - "Metric definitions turn regular expressions over the logs into CloudWatch metrics and tuning objectives"
  - "Managed spot training can cut cost by up to 90%; it needs checkpoints in S3 and MaxWaitTimeInSeconds ≥ MaxRuntimeInSeconds"
  - "Warm pools (KeepAlivePeriodInSeconds) reuse instances between matching jobs; local mode tests the container on your machine"
pretest: [tr-spot-checkpoints, tr-warm-pools]
labs: [script-mode-training]
---

The foundations module showed how a SageMaker AI training job runs a container. This lesson is
about the most common way to use it: **script mode**, where you bring a Python training script
and SageMaker AI runs it inside an AWS-maintained framework image.

## The script contract

```mermaid
flowchart LR
  S3in[(S3 channels<br/>train, validation)] -->|SM_CHANNEL_TRAIN<br/>SM_CHANNEL_VALIDATION| C[Your script in a<br/>framework container]
  H[Hyperparameters] -->|--epochs 20 --lr 0.01| C
  C -->|stdout: val_auc=0.91| CW[CloudWatch Logs<br/>and metrics]
  C <-->|/opt/ml/checkpoints| CK[(S3 checkpoints)]
  C -->|SM_MODEL_DIR| M[(model.tar.gz in S3)]
```

| What | Where |
|---|---|
| Input channels | `/opt/ml/input/data/<channel>`, also in `SM_CHANNEL_<CHANNEL>` |
| Hyperparameters | Command-line arguments (`--epochs 20`), also as JSON in `SM_HPS` |
| Model output | `/opt/ml/model` (`SM_MODEL_DIR`), packed into `model.tar.gz` in S3 at the end |
| Checkpoints | `/opt/ml/checkpoints`, synced to the S3 checkpoint location while the job runs |
| Other outputs | `/opt/ml/output/data` (`SM_OUTPUT_DATA_DIR`) for reports and plots |
| Cluster facts | `SM_NUM_GPUS`, `SM_HOSTS`, `SM_CURRENT_HOST` for distributed training |
| Failure reason | Write it to `/opt/ml/output/failure`; it appears in DescribeTrainingJob |

A skeleton that respects the contract:

```python
import argparse, json, os

def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--learning-rate", type=float, default=0.01)
    p.add_argument("--train", default=os.environ.get("SM_CHANNEL_TRAIN", "data/train"))
    p.add_argument("--validation", default=os.environ.get("SM_CHANNEL_VALIDATION", "data/validation"))
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "model"))
    return p.parse_args()

def main():
    args = parse_args()
    model, start_epoch = load_latest_checkpoint("/opt/ml/checkpoints")  # resume after Spot interruptions
    for epoch in range(start_epoch, args.epochs):
        train_one_epoch(model, args.train, args.learning_rate)
        auc = evaluate(model, args.validation)
        print(f"epoch={epoch} validation:auc={auc:.4f}")  # parsed by a metric definition
        save_checkpoint(model, epoch, "/opt/ml/checkpoints")
    save_model(model, args.model_dir)

if __name__ == "__main__":
    main()
```

Defaulting to local paths when the environment variables are missing lets the same script run
on your laptop.

## Launching the job

The **SageMaker Python SDK v3** uses `ModelTrainer` (the v2 SDK used framework `Estimator`
classes such as `PyTorch(...)`; both create the same `CreateTrainingJob` request):

```python
from sagemaker.train.model_trainer import ModelTrainer
from sagemaker.train.configs import SourceCode, Compute, InputData

trainer = ModelTrainer(
    training_image=pytorch_training_image_uri,      # an AWS framework image for your Region
    role="arn:aws:iam::111122223333:role/SageMakerTrainingRole",
    source_code=SourceCode(source_dir="src", entry_script="train.py",
                           requirements="requirements.txt"),
    compute=Compute(instance_type="ml.g5.xlarge", instance_count=1),
    hyperparameters={"epochs": 20, "learning-rate": 0.001},
    base_job_name="churn-pytorch",
)
trainer.train(input_data_config=[
    InputData(channel_name="train", data_source="s3://ml-data/churn/train/"),
    InputData(channel_name="validation", data_source="s3://ml-data/churn/validation/"),
])
```

To make metrics visible, add **metric definitions**: a name and a regular expression with one
capture group, such as `validation:auc=([0-9\.]+)`. SageMaker AI scans the log stream,
publishes the values as CloudWatch metrics for the job, and automatic model tuning can use one
of them as its objective. Built-in algorithms come with their metrics predefined.

```question
id: tr-q-metric-regex
prompt: A script prints lines like "epoch=4 validation:auc=0.8731". Which metric definition regex captures the AUC value?
choices:
  - text: "validation:auc=([0-9\\.]+)"
    correct: true
  - text: "epoch=([0-9]+)"
    why: That captures the epoch number.
  - text: "validation:auc"
    why: Without a capture group there is no value to publish.
  - text: "([a-z]+)=0.8731"
explanation: The first capture group of the regex becomes the metric value; anchor it on the metric's name so other numbers aren't matched.
```

## Input modes

| Mode | How data arrives | Use when |
|---|---|---|
| **File** (default) | Downloaded to the instance's volume before training starts | Small to medium datasets; simplest |
| **FastFile** | S3 objects appear as files and are streamed on first read | Large datasets read sequentially; fast start, no code change |
| **Pipe** | Streamed through a Linux FIFO; the script reads a stream | Built-in algorithms with RecordIO-protobuf, or code written for streams |

Training data can also come from Amazon EFS or FSx for Lustre file systems, which the MLA-C02
guide no longer emphasizes.

## Spending less and waiting less

| Feature | What it does | Configure |
|---|---|---|
| **Managed spot training** | Runs on spare EC2 capacity at a large discount (up to 90%); jobs can be interrupted and resumed | `EnableManagedSpotTraining`, `MaxWaitTimeInSeconds` ≥ `MaxRuntimeInSeconds`, a checkpoint S3 URI |
| **Checkpoints** | Saves progress so an interrupted or failed job resumes | `CheckpointConfig` (S3 URI, local path `/opt/ml/checkpoints`); the script saves and loads |
| **Warm pools** | Keeps instances alive after a job so the next matching job starts in seconds | `KeepAlivePeriodInSeconds` (up to an hour) in the resource configuration |
| **Local mode** | Runs the training container on your machine | `instance_type="local"` (or `local_gpu`) in the SDK |
| **Right-sized instances** | CPU for classic ML, GPU or Trainium for deep learning | Instance type and count; check utilization metrics |

With managed spot training, you pay only for the seconds the Spot instances actually ran, and
DescribeTrainingJob reports both training time and billable time.

```question
id: tr-q-spot-billing
prompt: A managed spot training job reports TrainingTimeInSeconds of 10,000 and BillableTimeInSeconds of 3,000. What does this mean?
choices:
  - text: The job paid for 3,000 seconds of Spot compute, a 70% saving compared to the same On-Demand time
    correct: true
  - text: The job was interrupted after 3,000 seconds and failed
  - text: The job will be billed for 13,000 seconds
  - text: Spot capacity was unavailable for 7,000 seconds
    why: Waiting for capacity isn't billed, but billable time reflects the discounted Spot usage, not idle time.
explanation: SageMaker AI reports the savings of managed spot training as the difference between training time and billable time.
```

```card
id: tr-c-script-contract
front: Which environment variables and paths does a script-mode training script use?
back: SM_CHANNEL_<NAME> for input channels, command-line arguments (and SM_HPS) for hyperparameters, SM_MODEL_DIR (/opt/ml/model) for the model, /opt/ml/checkpoints for checkpoints, SM_OUTPUT_DATA_DIR for other outputs.
```

```card
id: tr-c-spot-config
front: What does managed spot training require?
back: EnableManagedSpotTraining, MaxWaitTimeInSeconds ≥ MaxRuntimeInSeconds, and checkpoints (an S3 checkpoint location plus a script that saves and resumes) so interruptions don't restart training.
```

:::note
The course emulator can't run SageMaker AI training jobs. The **script-mode-training** lab
has you write a training script that follows this contract, run it locally against the same
directory layout, and validate a CreateTrainingJob request with managed spot training,
checkpoints and metric definitions.
:::

```reflect
prompt: Your team trains a PyTorch model nightly for 5 hours on ml.g5.2xlarge On-Demand instances, and during the day runs many 10-minute experiments that each wait 4 minutes to start. Propose changes to cost and turnaround, and say what the script must do to support them.
answer: "Nightly: managed spot training with a checkpoint S3 URI, MaxWait above MaxRuntime (for example 10 hours vs 6), and a script that saves a checkpoint each epoch and resumes from the latest one. Daytime: warm pools with a keep-alive period so consecutive experiments reuse instances, local mode for quick script checks, and FastFile mode if downloads slow the start. Metric definitions make each run's validation metric visible in CloudWatch for comparison."
```
