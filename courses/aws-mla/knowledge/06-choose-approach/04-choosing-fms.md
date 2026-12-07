---
title: Choosing a foundation model
minutes: 25
objectives:
  - Compare the ways to use foundation models on AWS - Amazon Bedrock, Bedrock Marketplace, SageMaker JumpStart and Custom Model Import
  - Select a model by task quality, modality, context window, latency, cost, language and customization support
  - Use evaluations on your own data, not public leaderboards, to make the final choice
  - Estimate how pricing options (on demand, batch, service tiers, Provisioned Throughput, prompt caching) affect the choice
key_points:
  - "Bedrock is serverless access to many model families through one API (Converse); JumpStart deploys models to SageMaker AI endpoints you control; Custom Model Import brings your own open-weight models into Bedrock"
  - "Filter by modality and context window first, then compare quality, latency (time to first token, tokens per second) and cost per request on your own evaluation set"
  - "Start with a capable model to find the quality ceiling, then keep the smallest, cheapest model that still meets the bar"
  - "Input and output tokens are priced separately; batch inference, the Flex tier and prompt caching lower cost, Priority and Provisioned Throughput buy performance or guaranteed capacity"
  - "Bedrock doesn't use your prompts or outputs to train models; open-weight models give you control of weights, hosting and licensing terms"
pretest: [ap-context-window, ap-small-model]
---

Choosing a foundation model is the generative AI version of choosing an algorithm. There are
dozens of candidates, and the right one is rarely the biggest: it is the cheapest, fastest model
that meets your quality bar on your own data.

## Where the models live

| Option | What you get | You manage |
|---|---|---|
| **Amazon Bedrock** (serverless) | Many model families through one API: Amazon Nova, Anthropic Claude, Meta Llama, Mistral AI, Cohere, DeepSeek, Qwen, OpenAI's open-weight models, plus image, video, speech and embedding models | Prompts, quotas, cost |
| **Bedrock Marketplace** | Over 100 more specialized models, deployed to SageMaker AI endpoints but called through Bedrock APIs | Endpoint instances and scaling |
| **SageMaker JumpStart** | Open-weight models deployed to your SageMaker AI endpoints, in your VPC, with fine-tuning scripts | Instances, containers, scaling, patching |
| **Bedrock Custom Model Import** | Your customized open-weight model (for example Llama, Mistral, Qwen, GPT-OSS) served on demand through Bedrock | The weights and the import job |
| **SageMaker HyperPod / training jobs** | Clusters to pre-train or deeply customize models | Almost everything |

## Selection criteria

| Criterion | Questions to ask |
|---|---|
| Task quality | How well does it do *my* task, in *my* domain and language? |
| Modality | Text only, or images, documents, video, audio? Do I need embeddings, image generation or speech? |
| Context window and output length | Do the prompt, retrieved context and answer fit? |
| Latency | Time to first token for chat, total time for batch; does it support streaming? |
| Cost | Price per input and output token at my volume; is batch or a cheaper tier possible? |
| Customization | Can it be fine-tuned, distilled or imported if I need that later? |
| Availability | Is it offered in my Regions, or through cross-Region inference within my data boundary? |
| Control and licensing | Do I need the weights (open-weight), my own VPC hosting, or specific license terms? |
| Safety | Does it work with Bedrock Guardrails; what do the provider's model card and the AWS AI Service Cards say about intended use and limits? |

:::exam
When a question says "least operational overhead" for a foundation model, the answer is usually
Bedrock. When it says "full control of the instances, container or VPC hosting" or "a model not
available in Bedrock", it is usually JumpStart on SageMaker AI.
:::

```question
id: ap-q-ttft
prompt: Users of a chat assistant on Amazon Bedrock complain that they stare at a blank screen for several seconds before the answer appears, although the total answer time is acceptable. What helps most?
choices:
  - text: Stream the response (for example with ConverseStream) and prefer a model with a low time to first token
    correct: true
  - text: Increase maxTokens
    why: That allows longer answers; it doesn't make the first token arrive sooner.
  - text: Switch to batch inference
    why: Batch is for asynchronous jobs and makes interactive latency worse.
  - text: Use a model with a larger context window
explanation: Perceived latency in chat is dominated by the time to the first token; streaming shows text as it is generated.
```

## Choose with evaluations

Public benchmarks are a starting filter, not an answer. The reliable method:

1. Build an **evaluation set** of real prompts (with reference answers where possible), covering
   easy, hard and edge cases.
2. Run a **capable model first** to see the quality ceiling for the task.
3. Try **smaller and cheaper models**; measure quality, latency and cost per request.
4. Keep the **smallest model that meets the bar**, and re-run the evaluation when models or
   prompts change.

Amazon Bedrock **model evaluation** runs this as a job: automatic metrics, **LLM-as-a-judge**
scoring, or **human** evaluation with your own reviewers, and it can evaluate RAG pipelines
too. The evaluation module covers the metrics.

```mermaid
flowchart LR
  E[(Evaluation set<br/>your prompts)] --> M1[Large model]
  E --> M2[Medium model]
  E --> M3[Small model]
  M1 & M2 & M3 --> J[Scores: quality,<br/>latency, cost]
  J --> D{Smallest model<br/>above the bar}
```

```question
id: ap-q-quality-ceiling
prompt: A team has no idea which of several Bedrock models will be good enough for extracting fields from emails. What is a sensible evaluation strategy?
choices:
  - text: Measure a highly capable model first to set the quality ceiling, then test smaller models on the same evaluation set and keep the cheapest one that meets the requirement
    correct: true
  - text: Start with the smallest model and stop as soon as it produces valid output for a few examples
    why: A handful of examples says little about accuracy on real traffic.
  - text: Pick the model with the highest public leaderboard score
  - text: Test each model on different prompts so the comparison covers more cases
    why: Models must be compared on the same set to be comparable.
explanation: A fixed evaluation set and a known quality ceiling turn model choice into a measurable cost-quality decision.
```

## How pricing shapes the choice

| Option | Effect |
|---|---|
| On demand | Pay per input and output token; output tokens usually cost several times more than input |
| Batch inference | Asynchronous jobs over files in S3, at a lower price than on demand for supported models |
| Service tiers | **Flex** is cheaper for work that tolerates slower processing; **Priority** costs more for faster responses; **Standard** is the default |
| Prompt caching | Repeated prompt prefixes (long instructions, documents) are billed at a discount and processed faster |
| Provisioned Throughput | Reserved model units for guaranteed throughput, billed per hour; also one way to serve customized models |
| Cross-Region inference | Routes requests across Regions in a geography (or globally) for more throughput; check your data residency rules |

Long prompts multiply cost: a 3,000-token instruction block sent with every request may cost
more than the answer. Prompt caching, shorter prompts or fine-tuning (which can replace
few-shot examples) all reduce it.

:::note
Amazon Bedrock doesn't store your prompts and outputs for training, and doesn't share them
with model providers. Control of data still matters for open-weight models you host: you are
responsible for patching, scaling and securing them.
:::

```card
id: ap-c-fm-criteria
front: Which criteria narrow the choice of a foundation model?
back: Modality and context window first, then quality on your own evaluation set, latency (time to first token, throughput), cost per request, customization options, Regional availability, control and licensing, and safety.
```

```card
id: ap-c-bedrock-vs-jumpstart
front: Bedrock or SageMaker JumpStart for a foundation model?
back: Bedrock for serverless access with the least operations. JumpStart when you need the model on your own SageMaker AI instances and containers, in your VPC, or a model Bedrock doesn't offer.
```

```reflect
prompt: You must pick a model for a multilingual customer-support assistant that answers from a knowledge base, handles 2 million requests a month, and must respond within 2 seconds. Which criteria would you check, in which order, and how would you make the final decision?
answer: "Filter by languages supported, context window (prompt + retrieved passages + answer) and Regional availability. Then build an evaluation set in all languages, measure answer quality (LLM judge plus human spot checks), time to first token and cost per request for a capable model and two or three smaller ones. Choose the smallest model above the quality bar within the latency budget; consider prompt caching for the fixed instructions and streaming for perceived latency."
```
