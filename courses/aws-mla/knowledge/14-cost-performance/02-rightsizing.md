---
title: Rightsizing training and inference
minutes: 25
objectives:
  - Match workloads to CPU, Graviton, GPU, Inferentia and Trainium instance families
  - Rightsize endpoints with load tests, utilization data, Inference Recommender and Compute Optimizer
  - Reduce training cost with Spot, efficient input pipelines and the right accelerators
  - Remove idle spend from notebooks, endpoints and storage
key_points:
  - "CPU and Graviton for classic ML and small models; NVIDIA GPUs for deep learning and LLMs; Inferentia for low-cost inference and Trainium for low-cost training of Neuron-supported models"
  - "Rightsizing needs data: load tests or Inference Recommender before launch, utilization history and Compute Optimizer afterwards"
  - "Match the inference option to the traffic pattern, and consolidate underused models with multi-model endpoints or inference components"
  - "Training savings: Managed Spot with checkpoints (up to 90%), input pipelines that keep GPUs busy, runtime limits, early stopping in tuning"
  - "Idle resources are the easiest savings: Studio idle shutdown, deleting unused endpoints, scaling to zero, lifecycle rules for old artifacts"
pretest: [cp-graviton, cp-inferentia]
---

Rightsizing means paying for the capacity a workload actually uses: the right family, the right
size, the right number, and nothing left running when idle.

## Instance families for ML

| Family | Examples | Best for | Watch for |
|---|---|---|---|
| General purpose and compute (x86) | ml.m7i, ml.c7i | Processing, classic ML training and inference | |
| **Graviton** (Arm) | ml.c7g, ml.m7g, ml.c8g, ml.r8g | CPU inference and processing at better price-performance | Containers must be built for arm64 |
| Memory optimized | ml.r7i, ml.r8g | Large in-memory datasets and feature processing | |
| **NVIDIA GPU** | ml.g5, ml.g6, ml.g6e, ml.p4d, ml.p5, ml.p6 | Deep learning training and inference, LLMs | Cost; check that the GPUs are busy |
| **AWS Inferentia2** | ml.inf2 | High-throughput, low-cost inference of supported models | Models are compiled with the Neuron SDK |
| **AWS Trainium** | ml.trn1, ml.trn2 | Lower-cost training (and inference) of supported models | Neuron SDK support for the architecture |
| Burstable | ml.t3 | Notebooks and development endpoints | Not for production load |

```question
id: cp-q-arm-image
prompt: After moving a CPU endpoint from ml.c6i to ml.c7g to save money, the container fails at startup with an "exec format error". What is wrong?
choices:
  - text: The image was built for x86; build and push an arm64 (or multi-architecture) image
    correct: true
  - text: Graviton instances don't support SageMaker AI endpoints
  - text: The model artifact is too large
  - text: The endpoint needs a GPU
explanation: Graviton runs Arm binaries, so the serving image and its native dependencies must be built for arm64.
```

## Rightsizing endpoints

1. **Before launch**, load-test candidate instance types (Inference Recommender, or your own
   tests) and pick the cheapest configuration that meets the latency goal at expected traffic.
2. **After launch**, compare utilization at peak with capacity: consistently low CPU or GPU
   use means downsize or consolidate; high use with rising latency means scale out or up.
3. **Find idle endpoints**: Compute Optimizer idle recommendations cover SageMaker AI endpoints
   (2026), or alarm on zero `Invocations` over several days.
4. **Make the model cheaper to serve**: compilation for Inferentia, quantization, distillation,
   batching requests, or speculative decoding for LLMs.

Match the inference option to traffic. With hypothetical prices of $0.10 per hour for an
instance and $0.00004 per GB-second for serverless:

| Traffic | Real-time endpoint, 1 instance | Serverless, 2 GB, 200 ms per request |
|---|---|---|
| 1 million requests a month | 730 hours x $0.10 = **$73** | 1,000,000 x 0.2 s x 2 GB x $0.00004 = **$16** |
| 10 million requests a month | **$73** (if one instance keeps up) | **$160** |

The break-even here is about 4.6 million requests a month; above it, the always-on instance is
cheaper, and below it serverless wins, if its cold starts are acceptable.

**Consolidate** underused models: a multi-model endpoint for many small models of one framework,
inference components for several LLMs sharing GPUs, multi-container endpoints for a few models
in different frameworks.

## Training cost

| Lever | Effect |
|---|---|
| Managed Spot Training with checkpoints | Up to 90% lower compute cost; interruptions resume from the last checkpoint |
| Input pipeline (FastFile mode, sharded and preprocessed data, enough loader workers) | GPUs stay busy instead of waiting for data |
| The right accelerator, and distributed training only when it scales well | No paying for idle devices |
| `MaxRuntimeInSeconds` | Caps runaway jobs |
| Bayesian or Hyperband tuning with early stopping | Fewer and shorter tuning jobs |
| Warm pools | Faster iteration on repeated experiments (you pay while instances stay warm) |

## Idle and forgotten resources

- **Studio**: idle shutdown for JupyterLab and Code Editor applications, set at the domain or
  user profile level, plus lifecycle configurations.
- **Endpoints**: delete development endpoints after use, scale to zero where supported.
- **Storage**: S3 lifecycle rules for old model artifacts and captured data, ECR lifecycle
  policies for old images, TTLs for online feature store records.
- **Ownership tags** on everything, so someone can be asked before a resource is deleted.

```question
id: cp-q-serverless-breakeven
prompt: Using the hypothetical prices in this lesson, a model gets 3 million requests a month at 200 ms and 2 GB each. Which option is cheaper?
choices:
  - text: Serverless inference, at about $48 a month versus about $73 for an always-on instance
    correct: true
  - text: The always-on instance, at about $73 versus about $480 for serverless
    why: 3,000,000 x 0.2 x 2 x $0.00004 is $48, not $480.
  - text: Both cost exactly the same
  - text: Batch transform, because it is always cheapest
    why: Batch transform doesn't serve real-time requests.
explanation: 3,000,000 x 0.2 s x 2 GB x $0.00004 = $48, which is below the $73 instance cost; the break-even is about 4.6 million requests.
```

```card
id: cp-c-instance-families
front: Which instance family fits which ML workload?
back: x86 or Graviton CPU for processing, classic ML and small models (Graviton needs arm64 images); NVIDIA GPU (g5, g6, g6e, p4d, p5, p6) for deep learning and LLMs; Inferentia2 (inf2) for low-cost inference and Trainium (trn1, trn2) for low-cost training of Neuron-supported models; burstable t3 for notebooks only.
```

```card
id: cp-c-rightsizing-signals
front: What signals tell you to downsize, consolidate or scale an endpoint?
back: Low CPU or GPU utilization at peak - downsize or consolidate (multi-model endpoints, inference components). High utilization with rising latency - scale out or up. Zero invocations for days - delete or scale to zero (Compute Optimizer flags idle endpoints).
```

```reflect
prompt: "A team runs five endpoints: two GPU endpoints with LLMs at 15% GPU utilization, one CPU endpoint at 70% during business hours and 5% at night, and two development endpoints nobody has called in a month. What would you change?"
answer: "Delete the two unused development endpoints (and add ownership tags and an idle alarm to prevent repeats). Move the two LLMs to inference components on one GPU endpoint, with copies scaling per model and possibly quantized weights, so they share accelerators. Add scheduled scaling to the CPU endpoint to reduce capacity at night, consider Graviton instances if the image can be built for arm64, and buy a SageMaker AI Savings Plan only for the baseline usage that remains steady."
```
