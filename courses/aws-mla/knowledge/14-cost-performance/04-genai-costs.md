---
title: Controlling foundation model costs
minutes: 25
objectives:
  - Estimate foundation model costs from input and output tokens, embeddings, vector storage and guardrails
  - Reduce token spend with prompt design, caching, routing, smaller models and retrieval tuning
  - Choose Bedrock pricing options by workload
  - Track and cap generative AI spend per application with metrics, logs, tags and budgets
key_points:
  - "Model cost = input tokens x input price + output tokens x output price; output tokens usually cost several times more, and reasoning tokens bill as output"
  - "Prompt caching cuts the cost of repeated prefixes (up to 90% on supported models); batch inference costs up to 50% less; the Flex tier discounts work that can wait"
  - "Smaller or distilled models, intelligent prompt routing, concise outputs and fewer, reranked RAG chunks reduce tokens per answer"
  - "Embeddings bill per input token; vector stores bill for storage, queries and sometimes minimum capacity; guardrails bill per text unit and policy"
  - "Measure tokens per request and per application (metrics, invocation logs, application inference profiles) and set budgets and alarms on them"
pretest: [cp-token-cost, cp-prompt-caching]
labs: [genai-usage-costs]
---

With foundation models, cost scales with **tokens**, not with servers. Every instruction,
example, retrieved chunk, conversation turn, tool result and generated word is billed.

## Where the money goes

| Driver | Billed as | Main levers |
|---|---|---|
| Input tokens: system prompt, history, retrieved context, tool results | Per input token | Shorter prompts, caching, fewer and better chunks, summarized history |
| Output tokens | Per output token, usually several times the input price | Concise instructions, `maxTokens`, structured outputs |
| Reasoning tokens | As output tokens | Lower reasoning effort or no reasoning for easy tasks |
| Agent steps | Tokens times the number of model calls | Better tools, iteration limits |
| Embeddings | Per input token embedded | Incremental ingestion, no duplicate chunks |
| Vector store | Storage, queries, minimum capacity for some stores | Store choice, embedding dimensions |
| Guardrails | Per text unit evaluated, per policy type | Only the policies you need |
| Customization | Training tokens x epochs, monthly model storage, then serving | Small high-quality datasets, on-demand deployment where possible |

## A worked estimate

A support assistant handles 1 million requests a month. Each request sends a 1,500-token system
prompt, 2,500 tokens of retrieved context (five chunks), 400 tokens of history and a 100-token
question, and receives 350 tokens. With hypothetical prices of $0.0003 per 1,000 input tokens
and $0.0025 per 1,000 output tokens:

| Item | Tokens a month | Cost |
|---|---|---|
| Input (4,500 per request) | 4,500 million | $1,350 |
| Output (350 per request) | 350 million | $875 |
| **Total** | | **$2,225** |

| Change | Effect | Saving |
|---|---|---|
| Cache the system prompt (cache reads at 10% of the input price in this example) | 1,500 million tokens cost $45 instead of $450 | $405 |
| Rerank and send three chunks instead of five | 1,000 million fewer input tokens | $300 |
| Ask for concise answers (250 instead of 350 tokens) | 100 million fewer output tokens | $250 |
| **New total** | | **about $1,270**, 43% less |

Real savings from caching are lower when traffic is sparse, because a cached prefix expires after
a few minutes (five for many models) and writing to the cache can cost more than a normal input
token.

```question
id: cp-q-cache-sparse
prompt: A team enabled prompt caching for a 5,000-token prefix, but the bill barely changed. Each tenant's prefix is reused only about every 20 minutes, and the model's cache lasts 5 minutes. What explains this?
choices:
  - text: Most requests miss the cache because it expires between uses, so the team pays to write the cache without many cheap reads
    correct: true
  - text: Prompt caching never reduces cost
  - text: The prefix is too short to cache
    why: 5,000 tokens is well above typical minimums.
  - text: Caching only works with batch inference
explanation: Caching pays off when the same prefix is reused within the cache lifetime; check cache read and write token counts in the usage data.
```

## Choosing a Bedrock pricing option

| Workload | Option |
|---|---|
| Interactive, spiky | On-demand (Standard), Priority on latency-critical paths, cross-Region profiles for capacity |
| Interactive, steady and high volume | Reserved tier (1 or 3 months of tokens per minute) or Provisioned Throughput |
| Through the API, can wait | Flex tier |
| Bulk offline work | Batch inference, up to 50% less than on-demand |
| Customized model | On-demand custom model deployment (per token) when supported and traffic is uneven; Provisioned Throughput when steady |
| Open-weight model | Custom Model Import (billed per active copy in 5-minute windows) or a SageMaker AI endpoint (instance hours), whichever matches utilization |

## Reducing tokens per answer

- **Prompts**: remove repeated instructions, keep only the examples that change results, use
  structured outputs instead of verbose prose, set `maxTokens` and stop sequences.
- **History**: keep the last few turns and a running summary instead of the whole conversation.
- **Retrieval**: metadata filters, reranking and smaller chunks send less but better context; a
  semantic cache answers repeated questions without calling the model.
- **Model choice**: the smallest model that passes your evaluations; **intelligent prompt
  routing** sends easy requests to a cheaper model in the same family; **distillation** trains a
  smaller model on a larger one's answers (AWS cites up to 75% lower cost with under 2% accuracy
  loss for suitable tasks).
- **Agents**: fewer steps through better tool design, and trimmed tool outputs.

## Embeddings and vector stores

Embedding the corpus is a one-time cost plus changes, so ingest incrementally and remove
duplicate chunks. Storage grows with vector count times dimensions: Titan Text Embeddings V2
offers 256, 512 or 1,024 dimensions and a binary output type, which shrink storage if retrieval
quality on your test set holds. For small or rarely queried collections, prefer stores without a
minimum capacity charge, such as S3 Vectors or a managed knowledge base.

```question
id: cp-q-verbose-output
prompt: An assistant's bill is dominated by output tokens. Answers average 900 tokens, but user research shows that people read about the first 200. Which change addresses this most directly?
choices:
  - text: Instruct the model to answer concisely (or in a defined structure) and set maxTokens to a sensible limit
    correct: true
  - text: Cache the system prompt
    why: Caching reduces input cost, not output length.
  - text: Retrieve more chunks
  - text: Switch to the Priority tier
explanation: Output tokens are the expensive ones; shorter, structured answers cut cost and usually improve the experience.
```

## Tracking and capping spend

- `InputTokenCount` and `OutputTokenCount` per model in CloudWatch, with alarms on unusual hourly
  usage.
- Invocation logs with `requestMetadata` for tokens per tenant, user or feature.
- **Application inference profiles** with cost allocation tags, so Cost Explorer and Budgets see
  each application's model spend.
- Limits in the application: per-user quotas (for example API Gateway usage plans), per-session
  token budgets for agents, and rate limits at the AgentCore gateway.

```card
id: cp-c-genai-cost-drivers
front: What drives the cost of a generative AI application?
back: Input tokens (prompt, history, context, tool results), output tokens (priced higher, including reasoning), number of model calls per request, embeddings, vector storage and queries, guardrail text units, and customization (training tokens, storage, serving capacity).
```

```card
id: cp-c-token-levers
front: Name six ways to cut token spend without losing quality.
back: Prompt caching for repeated prefixes; batch inference or Flex for work that can wait; concise or structured outputs with maxTokens; fewer, reranked RAG chunks and summarized history; smaller or distilled models and intelligent prompt routing; semantic caching of repeated questions.
```

```reflect
prompt: "Your agent costs three times the budget. Logs show 9 model calls per task on average, 6,000-token system prompts, full conversation history on every call and verbose tool outputs. Propose a plan and how you would verify it."
answer: "Cache the static system prompt; summarize history beyond the last few turns; trim tool outputs to the fields the model needs; improve tool descriptions and add an iteration limit to cut the number of calls; route simple tasks to a smaller model or use prompt routing. Verify each change against the evaluation test set for task success, then compare tokens per task and cost per task in CloudWatch and invocation logs before and after, with a budget alarm on the application's inference profile tag."
```
