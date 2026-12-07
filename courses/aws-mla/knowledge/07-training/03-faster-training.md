---
title: Faster training at scale
minutes: 25
objectives:
  - Find whether a training job is limited by data loading, compute, memory or communication
  - Choose between data parallelism, model (tensor and pipeline) parallelism and sharded data parallelism
  - Pick accelerators - GPU families, AWS Trainium or CPUs - for a training workload
  - Decide when SageMaker HyperPod and training plans fit better than ephemeral training jobs
key_points:
  - "Fix the bottleneck first: idle GPUs with busy CPUs mean the input pipeline is the problem, not the model"
  - "Data parallelism copies the model to every GPU and splits the batches; it speeds up models that fit on one GPU"
  - "Model parallelism (tensor, pipeline) and sharded data parallelism (FSDP) split the model state when it does not fit in one GPU's memory"
  - "Scale up before you scale out: mixed precision, larger GPUs and efficient data loading are cheaper than more nodes"
  - "SageMaker HyperPod gives persistent, self-healing clusters (Slurm or Amazon EKS) for long, large training runs; training plans reserve accelerator capacity in advance"
pretest: [tr-data-parallel, tr-model-parallel]
---

Training time is money and iteration speed. Before adding instances, find out what actually
limits the job, because more hardware only helps the part that is saturated.

## Find the bottleneck

SageMaker AI publishes instance metrics for each training job to CloudWatch: `CPUUtilization`,
`MemoryUtilization`, `GPUUtilization`, `GPUMemoryUtilization` and `DiskUtilization`.

| Observation | Bottleneck | Fix |
|---|---|---|
| GPUs at 20-40%, CPUs at 100% | Data loading and preprocessing | More data loader workers, preprocess ahead of time (Processing job), faster formats, more CPU per GPU |
| GPUs near 100%, run still too slow | Compute | Mixed precision, a faster GPU, then distributed training |
| Out-of-memory errors | GPU memory | Smaller per-device batch with gradient accumulation, mixed precision, activation checkpointing, sharding the model |
| Adding nodes barely helps | Communication between nodes | Instances with Elastic Fabric Adapter (EFA), larger per-GPU batches, fewer synchronizations |

**Scale up before you scale out.** One larger GPU instance with mixed precision is simpler and
often cheaper than a cluster of small ones.

## Distributed training strategies

```mermaid
flowchart TB
  subgraph DP[Data parallel]
    D1[GPU 1: full model<br/>batch part 1] --- AR((all-reduce<br/>gradients))
    D2[GPU 2: full model<br/>batch part 2] --- AR
    D3[GPU 3: full model<br/>batch part 3] --- AR
  end
  subgraph MP[Model parallel]
    M1[GPU 1: layers 1-10] --> M2[GPU 2: layers 11-20] --> M3[GPU 3: layers 21-30]
  end
```

| Strategy | How it works | Use when |
|---|---|---|
| **Data parallel** | Each GPU holds the whole model and processes a different slice of each batch; gradients are averaged (all-reduce) | The model fits on one GPU but the data is large |
| **Sharded data parallel** (PyTorch FSDP, ZeRO) | Like data parallel, but parameters, gradients and optimizer states are split across GPUs and gathered when needed | The model barely fits or doesn't fit; the most common choice for fine-tuning large models |
| **Tensor parallel** | Individual layers (matrix multiplications) are split across GPUs | Very large layers; usually within one node with fast links |
| **Pipeline parallel** | Groups of layers on different GPUs, with micro-batches flowing through | Very deep models across nodes |

On SageMaker AI, script mode supports PyTorch's `torchrun` (`distributed=Torchrun(...)` in the
SDK v3 `ModelTrainer`), and AWS adds libraries tuned for its network: the **SageMaker AI
distributed data parallelism** library for faster collective operations, and the **SageMaker AI
model parallelism** library, built on PyTorch FSDP with tensor parallelism.

```question
id: tr-q-scale-choice
prompt: A team fine-tunes a 13-billion-parameter model. In full precision, its weights, gradients and optimizer states need about four times the memory of one GPU on the instance. Which approach should it try first?
choices:
  - text: Sharded data parallelism (FSDP) across the instance's GPUs, with mixed precision
    correct: true
  - text: Plain data parallelism across more instances
    why: Every GPU would still need the full model state.
  - text: A CPU instance with more RAM
    why: Possible in theory but far too slow for a model this size.
  - text: Increase the batch size
explanation: Sharding splits the training state across GPUs so each holds only a part; mixed precision roughly halves the memory per value. Parameter-efficient fine-tuning (LoRA) would reduce memory further.
```

## Choosing accelerators

| Instance family | Hardware | Typical training use |
|---|---|---|
| ml.m, ml.c, ml.r | CPUs (Intel, AMD, Graviton) | Classic ML: XGBoost, scikit-learn, Linear Learner, Random Cut Forest |
| ml.g5, ml.g6, ml.g6e | One to eight mid-range NVIDIA GPUs | Fine-tuning small and medium models, computer vision, experiments |
| ml.p4d, ml.p5 and newer P instances | Eight high-end NVIDIA GPUs with EFA networking | Large-scale distributed training and fine-tuning |
| ml.trn1, ml.trn2 | AWS Trainium, with the Neuron SDK | Cost-efficient training of deep learning and generative models |

AWS Inferentia (Inf2) and Graviton target **inference**, covered in the deployment and cost
modules. For multi-node GPU training, use instance types with **EFA**, which gives the low
latency the gradient synchronization needs.

## SageMaker HyperPod and training plans

Training jobs are **ephemeral**: SageMaker AI creates the instances, runs your job and
removes them. For runs that last weeks on hundreds of accelerators, that model has gaps: a
failed node can stop the whole run, and researchers want a cluster they can log into.

**SageMaker HyperPod** provides **persistent clusters**, orchestrated with **Slurm** or **Amazon
EKS**:

- **Resiliency:** health checks find faulty nodes, replace them and resume the job from the
  last checkpoint automatically.
- **Recipes:** ready configurations for training and fine-tuning popular models, including
  Amazon Nova customization.
- **Task governance:** share one cluster across teams with quotas and priorities.

**Training plans** reserve accelerator capacity (for example a block of P5 or Trn2 instances)
for a future period, for training jobs or HyperPod clusters, so a planned run isn't delayed by
capacity shortages.

```question
id: tr-q-hyperpod-vs-jobs
prompt: A team retrains a 50 MB XGBoost model every night for 40 minutes. A colleague suggests moving it to SageMaker HyperPod. What do you recommend?
choices:
  - text: Keep ephemeral SageMaker AI training jobs; they bill only while the job runs and need no cluster management
    correct: true
  - text: Move to HyperPod for resiliency
    why: HyperPod targets long, large-scale runs; a persistent cluster would sit idle most of the day.
  - text: Move to a Slurm cluster on EC2
  - text: Use a training plan to reserve P5 capacity
    why: XGBoost runs on CPUs; reserved GPU capacity would be wasted.
explanation: Match the infrastructure to the workload. Short, periodic classic-ML training fits ephemeral jobs (with Spot where possible).
```

```card
id: tr-c-dp-vs-mp
front: Data parallelism or model parallelism?
back: Data parallelism when the model fits on one GPU and you need more throughput (copy the model, split the batch). Model parallelism or sharded data parallelism (FSDP) when the model state doesn't fit in one GPU's memory.
```

```card
id: tr-c-hyperpod
front: What does SageMaker HyperPod add over training jobs?
back: Persistent clusters (Slurm or EKS) that detect and replace faulty nodes and resume from checkpoints, recipes for foundation models, and task governance for shared clusters.
```

```reflect
prompt: A computer vision training job on one ml.g5.12xlarge (4 GPUs) takes 20 hours. CloudWatch shows GPU utilization at 35% and CPU at 95%. Your manager wants to move to four instances. What would you check and change first, and why?
answer: "The GPUs are starved: the input pipeline (image decoding and augmentation on the CPUs) is the bottleneck, so four instances would mostly add idle GPUs. First increase data loader workers, move expensive preprocessing to an offline Processing job (resized images in an efficient format), use FastFile mode, and turn on mixed precision. Re-measure; only then consider data-parallel training on more nodes."
```
