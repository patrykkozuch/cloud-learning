---
title: Prompting, RAG or fine-tuning?
minutes: 30
objectives:
  - Order the customization options from cheapest to most expensive and say what each one changes
  - Diagnose whether a gap is about knowledge, behavior, cost or domain language, and pick the matching technique
  - Choose a RAG pattern - vector, hybrid, reranked, structured, graph or agentic retrieval
  - Plan how a customized model is served on Amazon Bedrock or SageMaker AI
key_points:
  - "Climb the ladder only as far as needed: prompt engineering, then RAG, then fine-tuning or reinforcement fine-tuning; distillation for cost; continued pre-training and pre-training last"
  - "RAG adds knowledge (current facts, citations, access control); fine-tuning changes behavior (format, tone, task skill); they combine well"
  - "Reinforcement fine-tuning learns from a reward function instead of labeled answers; distillation trains a small student on a large teacher's responses"
  - "RAG patterns: vector, hybrid (keyword + vector), reranking, metadata filters, query decomposition, structured data (text to SQL), GraphRAG and agentic retrieval"
  - "Bedrock serves customized models with Provisioned Throughput or, for supported models, on-demand custom model deployments; imported models run on demand"
pretest: [ap-rag-changing-docs, ap-finetune-format]
---

When a foundation model falls short, the temptation is to fine-tune. Usually that is the
wrong first move. Each customization step needs more data, money and maintenance than the one
before, so climb only as far as the problem requires.

## The ladder

```mermaid
flowchart LR
  P[Prompt engineering<br/>minutes, no data] --> R[RAG<br/>days, your documents]
  R --> F[Supervised fine-tuning<br/>labeled examples]
  F --> RF[Reinforcement fine-tuning<br/>prompts + reward]
  RF --> C[Continued pre-training<br/>large unlabeled corpus]
  C --> S[Pre-training from scratch<br/>rarely justified]
  F -. smaller, cheaper model .-> D[Distillation<br/>teacher to student]
```

| Technique | What it changes | Data needed | Where on AWS |
|---|---|---|---|
| Prompt engineering | Instructions, examples, output format in the request | None, or a few examples | Bedrock Prompt Management to version prompts |
| RAG | What the model *knows* at answer time | Your documents or databases | Bedrock knowledge bases (managed or with your vector store), or your own pipeline |
| Supervised fine-tuning | Behavior: task skill, format, tone | Hundreds to thousands of labeled prompt-response pairs | Bedrock customization jobs; SageMaker AI (JumpStart, training jobs with LoRA) |
| Reinforcement fine-tuning | Behavior, optimized against a score | Prompts plus a reward function (Lambda grader or LLM judge) | Bedrock; SageMaker AI |
| Distillation | Moves a large model's quality on your task into a smaller one | Prompts (or invocation logs) | Bedrock model distillation |
| Continued pre-training | Domain language and knowledge | Large unlabeled domain corpus, mixed with general text | SageMaker AI (for example Amazon Nova recipes on HyperPod) |
| Bring your own model | Any open-weight model you customized | Model weights | Bedrock Custom Model Import, or SageMaker AI endpoints |

:::exam
The key distinction: **RAG adds knowledge, fine-tuning changes behavior.** Facts that change,
answers that must cite sources, or data with per-user permissions point to RAG. A format,
style or task the model does poorly even with good prompts points to fine-tuning.
:::

## Diagnose the gap

| Symptom | Most likely fix |
|---|---|
| Answers are generic or wrong about *your* products, policies or recent events | RAG |
| Answers must cite sources or respect who may see which document | RAG with metadata and access filters |
| The right content, but the wrong format or tone, despite clear instructions | Better prompts; then supervised fine-tuning |
| Long few-shot prompts make every request expensive | Supervised fine-tuning to replace the examples |
| The task has checkable answers (code that runs, math, SQL results) and quality is uneven | Reinforcement fine-tuning |
| A large model is good enough but too slow or costly at volume | A smaller model, distillation, prompt caching or batch |
| The model doesn't understand the domain's vocabulary at all | Continued pre-training, then fine-tuning |

```question
id: ap-q-combine
prompt: An HR assistant gives outdated answers about benefits that change every quarter, and it also ignores the required answer template even with clear instructions and examples. Which combination addresses both problems?
choices:
  - text: RAG over the current benefits documents, plus supervised fine-tuning on examples that follow the template
    correct: true
  - text: Fine-tuning every quarter on the new benefits documents
    why: That handles neither citations nor fast updates well, and fine-tuning is a poor way to store facts.
  - text: Continued pre-training on the benefits documents
  - text: A larger context window
    why: More room doesn't keep facts current or enforce a template.
explanation: Knowledge problems and behavior problems have different fixes, and the two techniques combine naturally.
```

## RAG patterns

Simple RAG (embed the question, fetch the nearest chunks, add them to the prompt) is the
starting point. When it misses, choose a pattern that addresses the failure:

| Pattern | Fixes | On AWS |
|---|---|---|
| Hybrid search | Exact terms (product codes, names) that vector search misses | OpenSearch, Bedrock knowledge bases with hybrid search |
| Reranking | Relevant chunks retrieved but ranked too low | Reranker models on Bedrock (Amazon Rerank, Cohere Rerank) |
| Metadata filtering | Wrong product, year, language or tenant | Filters on chunk metadata in the knowledge base or vector store |
| Query reformulation and decomposition | Multi-part questions, vague queries | Knowledge base query decomposition |
| Parent-child (hierarchical) chunks | Small chunks match well but lack context | Hierarchical chunking |
| Structured data retrieval | Questions about numbers in tables | Knowledge bases on Amazon Redshift (natural language to SQL) |
| GraphRAG | Questions that follow relationships between entities | Knowledge bases with Amazon Neptune Analytics |
| Agentic retrieval | Multi-hop questions that need planning and several searches | Agentic retrieval in Bedrock Managed Knowledge Base, or an agent with retrieval tools |

Since June 2026, a **Bedrock Managed Knowledge Base** can run the whole pipeline (connectors,
parsing, embeddings, managed vector storage, hybrid search, reranking and agentic retrieval).
A customer-managed knowledge base lets you pick the vector store and every setting. Module 8
covers retrieval tuning and module 11 knowledge base operations.

```card
id: ap-c-knowledge-vs-behavior
front: RAG or fine-tuning?
back: RAG adds knowledge at answer time (current facts, citations, access control). Fine-tuning changes behavior (format, tone, task skill). Use both when you need both.
```

## Serving a customized model

| Model | How it is served |
|---|---|
| Fine-tuned or distilled model in Bedrock | **Provisioned Throughput** (model units per hour), or an **on-demand custom model deployment** for supported models (such as Amazon Nova Micro, Lite, Pro and Nova 2 Lite, and Llama 3.3 70B), invoked with the deployment ARN as the model ID |
| Imported model (Custom Model Import) | On demand through `InvokeModel`, billed while model copies are active |
| Model fine-tuned on SageMaker AI | A SageMaker AI endpoint (real-time, serverless or asynchronous), or imported into Bedrock |

Remember the hidden costs: customization training is billed per token processed (times the
number of epochs), custom models have a monthly storage charge, and every new base model
version means re-running and re-evaluating the customization.

```question
id: ap-q-custom-serving
prompt: A team fine-tuned Amazon Nova Lite in Amazon Bedrock. Traffic is low and spiky, a few thousand requests a day. What is the most cost-effective way to serve it?
choices:
  - text: Create an on-demand custom model deployment and invoke it with the deployment ARN, paying per token
    correct: true
  - text: Buy Provisioned Throughput with a six-month commitment
    why: Reserved capacity is paid by the hour even when idle; it suits steady, high traffic.
  - text: Copy the model weights to a SageMaker AI endpoint
    why: Bedrock doesn't let you download weights of models fine-tuned from proprietary base models.
  - text: Use the base model instead, because fine-tuned models can't be invoked
explanation: For supported base models, on-demand deployments serve customized models without provisioned capacity, which fits low or variable traffic.
```

:::warning
Fine-tuning has its own failure modes: **catastrophic forgetting** (the model loses general
skills it had), **overfitting** to a small dataset, and **stale facts** baked into weights.
Keep a general evaluation set next to the task evaluation set, and compare against the base
model with good prompts and RAG before you ship.
:::

```card
id: ap-c-custom-model-serving
front: How can a model customized in Bedrock be served?
back: With Provisioned Throughput, or for supported models (Nova family, Llama 3.3 70B) with an on-demand custom model deployment that you call by its deployment ARN.
```

```reflect
prompt: A legal-tech startup's assistant misreads specialized contract terms, its answers miss clauses from the client's own contracts, and the monthly bill is too high. Which customization steps would you take, in which order, and why?
answer: "First improve prompts and add RAG over the client's contracts (with metadata per client and hybrid search for exact clause names), because missing clauses are a knowledge problem. Measure. If the terminology is still misread, fine-tune on labeled examples of clause interpretation; continued pre-training on SageMaker AI is a last resort if the vocabulary is truly foreign. For cost, test smaller models, prompt caching for fixed instructions, and distillation once quality is acceptable."
```
