---
title: Fine-tuning and other FM customization
minutes: 30
objectives:
  - Run a supervised fine-tuning job on Amazon Bedrock and read its training and validation metrics
  - Choose epochs, learning rate, warmup and batch size, and recognize overfitting and catastrophic forgetting
  - Compare full fine-tuning with parameter-efficient methods such as LoRA on SageMaker AI
  - Set up preference tuning, reinforcement fine-tuning and distillation
key_points:
  - "A Bedrock customization job takes JSONL training (and validation) data in S3, a service role, a base model and hyperparameters, and produces a custom model plus metrics files in S3"
  - "Nova understanding models expose epochCount (default 2), learningRate and learningRateWarmupSteps; larger datasets need fewer epochs"
  - "Falling training loss with rising validation loss means overfitting: fewer epochs, a lower learning rate, more varied data"
  - "LoRA trains small adapter matrices on frozen weights: less memory, small artifacts, less forgetting; full fine-tuning updates every weight"
  - "Preference tuning (DPO) learns from chosen/rejected pairs; reinforcement fine-tuning learns from a Lambda reward function; distillation fine-tunes a student on teacher responses"
pretest: [gc-epochs-overfit, gc-lora]
---

Fine-tuning changes a foundation model's weights so that a behavior you want becomes the
default: a format, a tone, a task skill. Done well, it shortens prompts and improves quality.
Done badly, it produces a model that memorized its training set and forgot everything else.

## A fine-tuning job on Amazon Bedrock

```mermaid
flowchart LR
  D[(train.jsonl<br/>validation.jsonl<br/>in S3)] --> J[Model customization job<br/>base model + hyperparameters]
  R[Service role:<br/>read data, write output,<br/>KMS key] --> J
  J --> M[Custom model]
  J --> X[(Training and validation<br/>metrics in S3)]
  M --> E[Evaluate vs base model]
  E --> S[Serve: on-demand deployment<br/>or Provisioned Throughput]
```

```python
import boto3

bedrock = boto3.client("bedrock")
bedrock.create_model_customization_job(
    jobName="support-tone-ft-2026-12-01",
    customModelName="support-tone-v1",
    roleArn="arn:aws:iam::111122223333:role/BedrockCustomizationRole",
    baseModelIdentifier=BASE_MODEL_ID,  # a fine-tunable base model in this Region
    customizationType="FINE_TUNING",
    trainingDataConfig={"s3Uri": "s3://ml-genai-data/support/train.jsonl"},
    validationDataConfig={"validators": [{"s3Uri": "s3://ml-genai-data/support/validation.jsonl"}]},
    outputDataConfig={"s3Uri": "s3://ml-genai-output/support/"},
    hyperParameters={"epochCount": "2", "learningRate": "0.00001", "learningRateWarmupSteps": "10"},
    customModelKmsKeyId=KMS_KEY_ARN,  # encrypt the custom model with your key
)
```

The service role needs read access to the training data, write access to the output prefix,
and use of the KMS keys; a VPC configuration can keep the job's data access private. The
data format is covered in the module on preparing data for generative AI.

## Hyperparameters and what they do

| Hyperparameter | Effect | Guidance |
|---|---|---|
| Epochs (`epochCount`) | Passes over the training set; cost grows with each | Start with the default (2 for Amazon Nova); larger datasets need fewer epochs |
| Learning rate (`learningRate`) | Size of weight updates | Fine-tuning uses small rates (around 1e-5 for Nova); too high destabilizes training |
| Warmup steps (`learningRateWarmupSteps`) | Steps over which the rate ramps up | Keep small for small datasets, or the rate never reaches its target |
| Batch size (`batchSize`, model-specific) | Examples per update | Fixed for some models; others allow tuning |
| Early stopping (some models) | Stops when validation loss stops improving | Anthropic Claude 3 Haiku exposes a threshold and a patience |

Training cost is the number of tokens in the training data multiplied by the number of
epochs, plus monthly storage for the custom model.

### Reading the metrics

| Pattern | Meaning | Action |
|---|---|---|
| Both losses fall and level off together | Good fit | Evaluate on task and general sets |
| Training loss falls, validation loss rises | Overfitting | Fewer epochs, lower learning rate, more varied data |
| Both losses stay high | Underfitting, or noisy or inconsistent data | Clean the data, more epochs or a higher rate, a stronger base model |
| Loss spikes or diverges | Learning rate too high | Lower it; add warmup |

```question
id: gc-q-small-dataset
prompt: A team fine-tunes Amazon Nova Lite on only 300 examples, with a large number of warmup steps. Validation loss barely improves. What is a likely cause, based on how warmup works?
choices:
  - text: With so few training steps, the learning rate is still ramping up when training ends, so it never reaches the target rate
    correct: true
  - text: Warmup steps delete part of the training data
  - text: Warmup only affects inference
  - text: The validation set is too large
explanation: Warmup increases the learning rate gradually over the given number of steps. Keep warmup small relative to the total number of steps on small datasets.
```

## Full fine-tuning or parameter-efficient fine-tuning

| | Full fine-tuning | Parameter-efficient (LoRA, adapters) |
|---|---|---|
| What changes | Every weight | Small added matrices; base weights frozen |
| GPU memory | Very high (weights, gradients, optimizer states) | Much lower; QLoRA also quantizes the frozen base |
| Artifact | A full model copy per task | Megabytes per adapter; one base model can serve many adapters |
| Forgetting risk | Higher | Lower |
| Quality | Highest ceiling with lots of data | Close to full fine-tuning for most tasks |

On **SageMaker AI** you control the method: JumpStart fine-tuning for supported models, the
SDK v3 trainers for supervised and preference fine-tuning, training jobs with your own scripts
(for example Hugging Face with LoRA), and HyperPod recipes for large models. Bedrock chooses the
method for you behind its customization job.

## Beyond supervised fine-tuning

| Method | Data | How the model learns | On AWS |
|---|---|---|---|
| **Preference tuning (DPO)** | Prompts with a chosen and a rejected response | Make the chosen response more likely than the rejected one | SageMaker AI (Nova customization recipes, SDK preference trainers) |
| **RLHF / RLAIF** | Human or AI preference labels used to train a reward signal | Reinforcement learning against the reward | SageMaker AI |
| **Reinforcement fine-tuning** | Prompts (or invocation logs) and a **reward function** in AWS Lambda | The model generates answers, the function scores them, the model shifts towards higher scores | Amazon Bedrock; SageMaker AI |
| **Distillation** | Prompts (or invocation logs); optional labeled pairs | A teacher model answers; a smaller student is fine-tuned on those answers | Amazon Bedrock model distillation |

Reward functions come in two styles: **verifiable** rules (the SQL returns the right rows, the
code passes its tests, the JSON is valid) and **model as judge** scoring against a rubric. To
use real traffic for distillation or reinforcement fine-tuning, turn on Bedrock **model
invocation logging** to S3 first.

```question
id: gc-q-adapter-serving
prompt: A company needs 12 task-specific variants of the same open-weight model and wants to keep hosting costs low on SageMaker AI. Which approach fits best?
choices:
  - text: Train a LoRA adapter per task and serve them on one base model, loading adapters per request (for example with inference components)
    correct: true
  - text: Fully fine-tune 12 copies and host each on its own endpoint
    why: Twelve full model copies multiply GPU memory and cost.
  - text: Use one prompt for all 12 tasks
    why: Possible for some tasks, but it ignores the need for task-specific behavior.
  - text: Continued pre-training of 12 models
explanation: Adapters are small and share the frozen base weights, so many tasks can share the same GPUs.
```

## Guarding against forgetting and regressions

Before shipping a customized model, compare it with the **base model plus your best prompt and
RAG** on three sets: the target task, a **general** set that catches catastrophic forgetting,
and a **safety** set (harmful requests, PII, jailbreak attempts), because fine-tuning can weaken
safety behavior learned by the base model. Keep the evaluation sets fixed so every new version
is compared on the same data.

```card
id: gc-c-ft-hyperparameters
front: Which hyperparameters does a Bedrock fine-tuning job for Amazon Nova expose, and what are the defaults' rationale?
back: epochCount (default 2; fewer for large datasets), learningRate (around 1e-5; small to keep pre-trained knowledge) and learningRateWarmupSteps (small for small datasets).
```

```card
id: gc-c-lora
front: How does LoRA fine-tuning work?
back: It freezes the base model's weights and trains small low-rank matrices added to some layers; the result is a small adapter, with less memory needed and less forgetting.
```

```reflect
prompt: A fine-tuned support model scores 15% better than the base model on the task set, but its refusal rate on harmful requests dropped from 98% to 85%. Training used 3 epochs on 40,000 examples. What would you investigate and change before release?
answer: "The safety regression is a form of forgetting. Check whether the training data contains unsafe or overly compliant examples and remove them; add refusal examples to the mix; try fewer epochs (1–2 for a dataset this size) or a lower learning rate; consider LoRA. Re-run task, general and safety evaluations, and keep Bedrock Guardrails in front of the model regardless."
```
