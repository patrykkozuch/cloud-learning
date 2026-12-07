---
title: Hosting patterns and containers
minutes: 25
objectives:
  - Choose between one model per endpoint, multi-model endpoints, multi-container endpoints, inference pipelines and inference components
  - Split traffic with production variants and test with shadow variants
  - Use prebuilt containers or build your own that follows the SageMaker AI serving contract
  - Select CPU, GPU, Inferentia or Graviton instances for inference, with help from Inference Recommender
key_points:
  - "Multi-model endpoints: many models of the same framework share instances; models load from S3 on first use (cold start) and are evicted when memory is needed"
  - "Multi-container endpoints: up to 15 different containers on one endpoint, invoked directly; inference pipelines: 2-15 containers in sequence per request"
  - "Inference components: several models on shared instances with per-model CPU, accelerator and memory allocation, independent scaling and scale to zero"
  - "A custom serving container answers GET /ping and POST /invocations on port 8080 and reads the model from /opt/ml/model; images live in Amazon ECR"
  - "Inference Recommender load-tests instance types; Inferentia and Graviton often cut cost per inference"
pretest: [dp-mme, dp-inference-pipeline]
labs: [endpoint-config]
---

The default is one model on one endpoint. That is simple, but at scale it wastes money: thousands
of tenant models, a preprocessing step that needs its own container, or several LLMs that each
use a fraction of a GPU. SageMaker AI has a pattern for each.

## Patterns at a glance

| Pattern | What shares the endpoint | Choose it when |
|---|---|---|
| One model per endpoint | Nothing | High traffic, strict latency, simple operations |
| **Multi-model endpoint (MME)** | Many models, **same container/framework**, loaded from S3 on demand | Hundreds to thousands of similar models (per customer, per region), each used occasionally |
| **Multi-container endpoint** | Up to 15 **different** containers, each called directly | A few low-traffic models built with different frameworks |
| **Inference pipeline** | 2-15 containers run **in sequence** for every request | Preprocessing, model and postprocessing as one call |
| **Inference components** | Several models with their own resource allocation and scaling | Packing foundation models or other large models onto GPU instances; scale idle models to zero |
| **Production variants** | Versions of a model, with traffic weights | A/B tests, gradual rollouts; shadow variants for silent testing |

```mermaid
flowchart LR
  subgraph MME[Multi-model endpoint]
    R1[Request<br/>TargetModel=cust-42.tar.gz] --> C1[One container]
    C1 -. loads on demand .-> S3[(S3 prefix with<br/>3,000 models)]
  end
  subgraph IP[Inference pipeline]
    R2[Request] --> P1[Preprocess<br/>scikit-learn] --> P2[Model<br/>XGBoost] --> P3[Postprocess]
  end
```

### Multi-model endpoints

- All models are stored under one S3 prefix; the request names the model with `TargetModel`.
- The first request for a model downloads and loads it (a **cold start**); popular models stay
  in memory, and the least recently used ones are unloaded when memory runs short.
- CPU MMEs suit classic models; GPU MMEs use NVIDIA Triton for deep learning models.
- Not a fit when every model needs consistently low latency, or when models need different
  frameworks.

```question
id: dp-q-mme-latency
prompt: A company moved 800 per-region pricing models to a multi-model endpoint and cut costs, but a few rarely used regions now see 5-second responses on their first call of the day, which breaks their SLA. What is the most targeted fix?
choices:
  - text: Host the latency-critical models on their own endpoint (or keep them warm), and leave the rest on the multi-model endpoint
    correct: true
  - text: Move all 800 models to individual endpoints
    why: That throws away the savings for models that tolerate cold starts.
  - text: Switch to batch transform
  - text: Reduce the instance's memory
    why: Less memory means more evictions and more cold starts.
explanation: Multi-model endpoints trade occasional load latency for cost; models with strict latency requirements need dedicated capacity.
```

### Inference components

An inference component deploys one model onto an endpoint's instances with explicit resource
requirements (CPU cores, number of accelerators, minimum memory) and a number of **copies**.
SageMaker AI places copies on instances, scales them per model, can scale an unused model to
**zero copies**, and can scale the instances underneath (managed instance scaling). LoRA
adapters can be deployed as separate inference components on top of a base model component, so
many fine-tuned variants share one copy of the base weights.

## Production and shadow variants

An endpoint configuration can list several **production variants**, each with its own model,
instance type and **weight**. Traffic is split by weight, or a client targets one variant with
`TargetVariant`. A **shadow variant** receives a copy of the traffic, and its responses are only
logged. Weights can be changed without redeploying (`UpdateEndpointWeightsAndCapacities`).

## Containers

| Option | Use |
|---|---|
| Prebuilt framework containers (PyTorch, TensorFlow, scikit-learn, XGBoost, Hugging Face) | Your model artifact plus an inference script (`model_fn`, `predict_fn` and similar handlers) |
| Large model inference (LMI) containers | LLMs with vLLM or TensorRT-LLM, tensor parallelism and continuous batching |
| NVIDIA Triton | Many deep learning frameworks, GPU MMEs, ensembles |
| Your own container | Anything else, as long as it follows the serving contract |

The **serving contract** for your own (OCI-compliant) image, stored in **Amazon ECR**:

- Start a web server on **port 8080**.
- Answer `GET /ping` with HTTP 200 when healthy, and serve predictions on `POST /invocations`.
- Read the model artifact that SageMaker AI unpacks into `/opt/ml/model`.
- Respond within the endpoint's timeout and keep startup within the health-check window.

## Choosing instances

| Family | Inference use |
|---|---|
| ml.c / ml.m (Intel, AMD), ml.c7g and other Graviton types | Classic ML and small deep learning models; Graviton often has the best price-performance for CPU inference |
| ml.g5, ml.g6, ml.g6e | Deep learning and LLM inference on NVIDIA GPUs |
| ml.p4d, ml.p5 | The largest models, highest throughput |
| ml.inf2 (AWS Inferentia2) | High-throughput, low-cost inference for supported transformer and vision models, compiled with the Neuron SDK |

**SageMaker AI Inference Recommender** runs load tests of your model on candidate instance
types (a default job in under an hour, or an advanced job with your own traffic pattern and
latency target) and reports throughput, latency and cost per inference.

```question
id: dp-q-adapter-components
prompt: A team fine-tuned 20 LoRA adapters for one open-weight base model, one per business unit, each with modest traffic. How can it serve them on SageMaker AI with the least GPU cost?
choices:
  - text: Deploy the base model as an inference component and each adapter as an adapter inference component that shares it
    correct: true
  - text: Merge each adapter into a full model copy and deploy 20 endpoints
    why: Twenty full copies multiply GPU memory and instances.
  - text: Use a multi-model endpoint on CPU instances
  - text: Use batch transform for every request
explanation: Adapter inference components load small adapters on top of one shared base model, so many variants share the same accelerators.
```

```card
id: dp-c-hosting-patterns
front: Multi-model endpoint, multi-container endpoint or inference pipeline?
back: MME - many models, same framework, loaded on demand. Multi-container - up to 15 different containers, each invoked directly. Inference pipeline - 2-15 containers run in sequence per request.
```

```card
id: dp-c-container-contract
front: What must a custom SageMaker AI inference container implement?
back: A web server on port 8080 with GET /ping (health) and POST /invocations (predictions), loading the model from /opt/ml/model; the image is pushed to Amazon ECR.
```

```reflect
prompt: "You host: (a) 1,200 small per-store demand models in scikit-learn, (b) a fraud model that needs feature preprocessing identical to training, and (c) three 8B-parameter LLMs used at different times of day. Propose a hosting pattern for each."
answer: "(a) A CPU multi-model endpoint with the models under one S3 prefix (accept cold starts, or warm the busiest stores). (b) An inference pipeline with the preprocessing container (the same transformer code as training) followed by the model container on a real-time endpoint. (c) Inference components on a GPU endpoint, one per LLM with its own accelerator allocation and auto scaling, scaling idle models to zero."
```
