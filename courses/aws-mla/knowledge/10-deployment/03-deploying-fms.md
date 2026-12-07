---
title: Deploying foundation models
minutes: 30
objectives:
  - Choose between Bedrock on-demand tiers, cross-Region inference, batch inference, Reserved capacity and Provisioned Throughput
  - Serve customized and imported models through Amazon Bedrock
  - Host open-weight models on SageMaker AI and size GPU memory for them
  - Stream responses and route LLM traffic efficiently
key_points:
  - "Bedrock on-demand bills per token; geographic (us., eu.) and global. cross-Region inference profiles add capacity by routing to other Regions"
  - "Service tiers are chosen per request: Priority is faster at a premium, Standard is the default, Flex is cheaper and slower; Reserved buys tokens-per-minute capacity for 1 or 3 months"
  - "Batch inference reads JSONL from S3 at a discount; Provisioned Throughput buys model units by the hour, with no commitment or a 1- or 6-month term"
  - "Customized models run through on-demand custom model deployment (selected models) or Provisioned Throughput; Custom Model Import serves open-weight models billed per active copy in 5-minute windows"
  - "GPU memory = weights (parameters x bytes per parameter) + KV cache (grows with context length and concurrency); quantization and tensor parallelism make large models fit"
pretest: [dp-cross-region, dp-provisioned-throughput]
labs: [genai-usage-costs]
---

A foundation model can run behind a managed API (**Amazon Bedrock**) or on instances you
choose (**SageMaker AI**). The right answer depends on whether the model is available as a
managed model, how much control you need, and the shape of your traffic.

| | Amazon Bedrock | SageMaker AI endpoint |
|---|---|---|
| You manage | Nothing below the API | Instances, containers, scaling |
| Billing | Per token, or reserved capacity | Per instance-hour |
| Models | Managed catalog, your customized and imported models, Marketplace models | Anything you can put in a container: JumpStart, Hugging Face, your own |
| Idle cost | None on demand | Instances keep running unless you scale to zero |
| Choose it for | Fast start, spiky traffic, built-in guardrails, knowledge bases and evaluations | Custom serving engines, special hardware, steady volume where instance-hours beat token prices |

## Bedrock capacity options

```mermaid
flowchart TD
  A[Bedrock workload] --> B{Answer needed now?}
  B -- No, within hours or days --> C[Batch inference<br/>JSONL in S3]
  B -- Yes --> D{Predictable volume that<br/>must not be throttled?}
  D -- Yes --> E[Reserved tier or<br/>Provisioned Throughput]
  D -- No --> F{Latency or price?}
  F -- Fastest --> G[Priority tier]
  F -- Cheapest --> H[Flex tier]
  F -- Balanced --> I[Standard tier]
```

| Option | How | Billing | Fits |
|---|---|---|---|
| **Standard** tier | Default for InvokeModel and Converse | Per input and output token | Most workloads |
| **Priority** tier | `serviceTier={"type": "priority"}` per request | Premium per token | Customer-facing paths that need the fastest responses, without a reservation |
| **Flex** tier | `serviceTier={"type": "flex"}` | Discount per token | Evaluations, summarization, background agent work that can wait |
| **Reserved** tier | Reserve input and output tokens per minute for 1 or 3 months through your AWS account team; excess traffic overflows to Standard | Fixed monthly price per 1K tokens per minute | Mission-critical traffic with a predictable volume |
| **Batch inference** | `CreateModelInvocationJob` with JSONL records in S3 (InvokeModel or Converse format), results written to S3, timeout 24-168 hours | Discount on supported models | Large offline jobs |
| **Provisioned Throughput** | Buy **model units**, then invoke with the provisioned model's ARN | Hourly per model unit; no commitment, 1 month or 6 months (longer is cheaper) | Customized models that can't use on-demand deployment; guaranteed throughput |

Two details that show up in troubleshooting questions: your on-demand quota is **shared** by the
Priority, Standard and Flex tiers (Reserved capacity is separate), and CloudWatch reports a
`ResolvedServiceTier` dimension that shows which tier actually served each request.

### Cross-Region inference

An **inference profile** lets Bedrock route a request from your source Region to another Region
with spare capacity.

- **Geographic** profiles (IDs such as `us.amazon.nova-2-lite-v1:0` or `eu.amazon.nova-2-lite-v1:0`)
  stay within one geography, which matters for data residency.
- **Global** profiles (`global.amazon.nova-2-lite-v1:0`) can route to supported Regions worldwide
  for the most throughput.
- **Application inference profiles** are profiles you create and tag, so token usage can be
  tracked per application or team in Cost Explorer.

Requests are logged in CloudTrail in the source Region. IAM policies must allow the profile and
the model, and a service control policy that denies other Regions can block the routing.

Some models also offer **latency-optimized inference** in selected Regions
(`performanceConfig={"latency": "optimized"}`). Check the model card before relying on it.

```question
id: dp-q-scp-cris
prompt: A team switched its Bedrock calls in us-east-1 to a US cross-Region inference profile to avoid throttling. Some requests now fail with AccessDenied. The organization's service control policy denies every Region except us-east-1. What should the team change?
choices:
  - text: Allow Bedrock inference in the destination Regions that the profile routes to in the SCP
    correct: true
  - text: Switch to the Flex service tier
    why: The tier changes price and priority, not where requests are allowed to run.
  - text: Add a resource-based policy to the model
  - text: Create a new IAM user with AdministratorAccess
    why: An SCP limits every principal in the account, including administrators.
explanation: Cross-Region inference runs requests in other Regions of the geography, so an SCP that blocks those Regions blocks the requests.
```

## Customized and imported models on Bedrock

| Model | How it runs | Billing |
|---|---|---|
| Fine-tuned or distilled Nova Micro, Lite, 2 Lite or Pro (us-east-1), Llama 3.3 70B (us-west-2) | **On-demand custom model deployment**: `CreateCustomModelDeployment`, then call Converse with the deployment ARN as `modelId` | Per token |
| Other customized models | **Provisioned Throughput** | Per model unit per hour |
| Open-weight model trained elsewhere (Llama, Mistral, Mixtral, Qwen, GPT-OSS and other supported architectures) | **Custom Model Import** from Hugging Face safetensors in S3; InvokeModel on demand | Custom Model Units per active model copy, in 5-minute windows |
| Specialized model from **Bedrock Marketplace** | Deployed onto a managed endpoint whose instance type and count you choose, called through Bedrock APIs | Instance hours, plus any fee the model provider charges |

Custom Model Import adds and removes model copies as demand changes. Low cost for sporadic
traffic comes with a trade-off: when no copy is running, the next request waits while one loads.

## Open-weight models on SageMaker AI

**SageMaker JumpStart** deploys catalog models (some require accepting a license) with tested
defaults. Under the hood it uses **large model inference (LMI)** containers, which bundle serving
engines such as vLLM and TensorRT-LLM with:

- **Tensor parallelism**: one model sharded across the GPUs of an instance.
- **Continuous batching**: new requests join the running batch between generation steps.
- **Paged KV cache**, quantization (AWQ, GPTQ, FP8) and speculative decoding.
- **Token streaming** to the client.

For several LLMs on one fleet, use inference components with managed instance scaling:

```python
import boto3

sm = boto3.client("sagemaker")
sm.create_endpoint_config(
    EndpointConfigName="genai-config",
    ExecutionRoleArn=role_arn,  # the role SageMaker AI uses for inference components
    ProductionVariants=[{
        "VariantName": "AllTraffic",
        "InstanceType": "ml.g6e.2xlarge",
        "InitialInstanceCount": 1,
        "ManagedInstanceScaling": {"Status": "ENABLED", "MinInstanceCount": 0, "MaxInstanceCount": 4},
        "RoutingConfig": {"RoutingStrategy": "LEAST_OUTSTANDING_REQUESTS"},
    }],
)
sm.create_endpoint(EndpointName="genai", EndpointConfigName="genai-config")
sm.create_inference_component(
    InferenceComponentName="support-llm",
    EndpointName="genai",
    VariantName="AllTraffic",
    Specification={
        "ModelName": "support-llm-lmi",  # a SageMaker AI model that uses an LMI image
        "ComputeResourceRequirements": {
            "NumberOfAcceleratorDevicesRequired": 1,
            "MinMemoryRequiredInMb": 16384,
        },
    },
    RuntimeConfig={"CopyCount": 1},
)
```

Routing matters for LLMs because requests that share a long prompt prefix (a system prompt,
a document) can reuse a copy's KV cache. Besides least outstanding requests and random routing,
real-time endpoints offer **prefix-aware** routing and, since November 2026, **KV cache-aware**
routing for the vLLM container, which sends a request to the copy that already holds the longest
matching prefix and lowers time to first token.

## Sizing GPU memory

**Weights** need parameters x bytes per parameter:

| Precision | Bytes per parameter | 8B model | 70B model |
|---|---|---|---|
| FP32 | 4 | 32 GB | 280 GB |
| BF16 / FP16 | 2 | 16 GB | 140 GB |
| INT8 / FP8 | 1 | 8 GB | 70 GB |
| INT4 | 0.5 | 4 GB | 35 GB |

The **KV cache** stores keys and values for every token of every active sequence:
2 x layers x KV heads x head dimension x bytes per value, per token. For an 8B model with
32 layers, 8 KV heads and 128-dimensional heads in BF16, that is 2 x 32 x 8 x 128 x 2 bytes =
128 KiB per token. Sixteen concurrent 8,192-token sequences hold 131,072 tokens, about 17 GB.

Weights (16 GB) plus cache (17 GB) plus runtime overhead won't fit one 24 GB GPU
(ml.g5.xlarge or ml.g6.xlarge). Options: one 48 GB GPU (ml.g6e.xlarge), tensor parallelism
across four 24 GB GPUs (ml.g5.12xlarge), quantized weights, or a shorter maximum context and
fewer concurrent sequences.

```question
id: dp-q-70b-fit
prompt: A team must host an open-weight 70-billion-parameter model in BF16 on SageMaker AI without quantization. Which configuration can hold the weights with room for the KV cache?
choices:
  - text: An ml.p4d.24xlarge (8 x 40 GB GPUs) with a tensor parallel degree of 8
    correct: true
  - text: An ml.g5.2xlarge (1 x 24 GB GPU)
    why: The weights alone need about 140 GB.
  - text: An ml.c7g.16xlarge
    why: A CPU instance without accelerators is far too slow for a 70B LLM.
  - text: An ml.g6.xlarge with INT8 weights
    why: The question rules out quantization, and even INT8 weights need about 70 GB.
explanation: At 2 bytes per parameter the weights need about 140 GB, so they must be sharded across GPUs whose combined memory leaves headroom for the KV cache.
```

## Streaming responses

Users judge chat applications by **time to first token**, so stream tokens as they are generated:

- SageMaker AI: `InvokeEndpointWithResponseStream`, with a container that streams (LMI does).
- Bedrock: `ConverseStream` or `InvokeModelWithResponseStream`.

```python
runtime = boto3.client("bedrock-runtime")
response = runtime.converse_stream(
    modelId="us.amazon.nova-2-lite-v1:0",
    messages=[{"role": "user", "content": [{"text": question}]}],
    inferenceConfig={"maxTokens": 512},
)
for event in response["stream"]:
    if "contentBlockDelta" in event:
        print(event["contentBlockDelta"]["delta"].get("text", ""), end="", flush=True)
    elif "metadata" in event:
        usage = event["metadata"]["usage"]  # inputTokens and outputTokens for cost tracking
```

## Deploying a RAG application

A deployed retrieval-augmented generation (RAG) application has four parts, and each one has
settings to tune:

| Part | Options | Settings |
|---|---|---|
| Embedding model | Titan Text Embeddings V2 or Cohere Embed on Bedrock, or your own on a SageMaker AI endpoint | Dimensions, normalization; the same model for documents and queries |
| Vector store | Bedrock managed knowledge base storage, OpenSearch Serverless, Aurora PostgreSQL with pgvector, S3 Vectors, Neptune Analytics for graphs | Index type, metadata fields for filtering |
| Retrieval | Bedrock knowledge base Retrieve or your own code | Number of results, hybrid or semantic search, metadata filters, a reranking model (Amazon Rerank or Cohere Rerank), query decomposition |
| Generator | A Bedrock model or your own endpoint | Prompt template, guardrail, maximum tokens |

Module 11 covers creating and refreshing knowledge bases.

```card
id: dp-c-bedrock-capacity
front: Bedrock - Priority, Standard, Flex, Reserved, batch or Provisioned Throughput?
back: Priority = fastest, premium per token. Standard = default. Flex = cheaper, slower. Reserved = tokens per minute for 1 or 3 months, overflow to Standard. Batch = JSONL in S3, discounted, hours to days. Provisioned Throughput = model units per hour (none, 1 or 6 months), needed by most customized models.
```

```card
id: dp-c-gpu-memory
front: How do you estimate GPU memory for serving an LLM?
back: Weights = parameters x bytes (BF16 = 2, INT8 = 1, INT4 = 0.5) plus KV cache = 2 x layers x KV heads x head dim x bytes, per token, times all tokens of all concurrent sequences, plus runtime overhead.
```

```reflect
prompt: "Pick a serving option for each workload: (a) a customer support assistant with spiky daytime traffic, (b) a weekly job that classifies 5 million tickets, (c) an open-weight model your team fine-tuned on SageMaker AI, called a few hundred times a day."
answer: "(a) Bedrock on demand through a geographic cross-Region inference profile, using the Priority tier on the latency-critical path and streaming responses. (b) Bedrock batch inference with JSONL in S3, or the Flex tier if the job must call the API. (c) Custom Model Import if the architecture is supported, accepting occasional cold starts, or a SageMaker AI inference component that scales to zero."
```
