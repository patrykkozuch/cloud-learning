---
title: End-to-end case studies
minutes: 30
objectives:
  - Trace a real-time tabular ML system through all four exam domains
  - Trace a retrieval augmented generation assistant from documents to operations
  - Trace an agent from tools and permissions to evaluation and monitoring
  - Justify each design choice with the requirement that decides it
key_points:
  - "Fraud detection - streaming features into Feature Store, XGBoost with imbalance handling and PR AUC, a real-time endpoint with canary rollout, data capture and drift alarms, KMS, VPC and least privilege"
  - "RAG assistant - clean and mask documents, parse and chunk for the content, a knowledge base with metadata filters, prompt versions and evaluations, guardrails, token metrics and cost tags"
  - "Agent - AgentCore Runtime sessions, tools behind a gateway with Cedar policies, user-scoped identity, memory, observability traces and online evaluations"
  - "Every component choice traces back to a requirement - latency, freshness, cost, explainability, safety or audit"
pretest: [ex-point-in-time, ex-kb-freshness]
---

Exam scenarios are slices of systems like these. Walking through complete designs shows how the
domains connect and which requirement drives each choice.

## Case 1: real-time card fraud detection

**Requirements**: score each card transaction in under 100 ms; use spending patterns from the
last hour; explain declines to customers; retrain weekly; PCI data stays encrypted and private.

```mermaid
flowchart LR
  TX[Transactions] --> KDS[Kinesis Data Streams]
  KDS --> FL[Managed Service<br/>for Apache Flink]
  FL --> FS[Feature Store<br/>online and offline]
  KDS --> FH[Data Firehose] --> S3[(S3 data lake)]
  S3 --> GL[Glue ETL and<br/>Data Quality]
  GL --> PIPE[SageMaker Pipeline<br/>train, evaluate, register]
  PIPE --> REG[Model Registry]
  REG --> EP[Real-time endpoint]
  FS --> APP[Payment service]
  APP --> EP
  EP --> CAP[Data capture] --> MON[Drift checks<br/>and alarms]
```

| Domain | Decision | Why |
|---|---|---|
| Data | Flink computes one-hour aggregates into the online store | Fresh features in milliseconds; the offline store gives point-in-time training data |
| Data | Glue Data Quality gates the weekly training set | Bad data stops before training |
| Develop | XGBoost with class weights, stratified time-based validation, PR AUC | 0.3% fraud makes accuracy useless; time-based splits avoid leakage |
| Develop | SHAP attributions per decision | Customers and regulators need reasons |
| Deploy | Real-time endpoint in two Availability Zones, target tracking on invocations per instance | Steady, latency-critical traffic |
| Deploy | Pipeline with condition step, registry approval, blue/green canary with alarm rollback | Safe weekly releases |
| Operate | Data capture, PSI per feature, prediction drift, chargeback-based quality later | Labels arrive weeks late |
| Operate | KMS keys everywhere, VPC with endpoints, network isolation, invoke-only role for the payment service | PCI requirements and least privilege |

```question
id: ex-q-case-fraud-threshold
domain: develop
prompt: In the fraud system, investigators can review at most 2,000 alerts a day, and missing fraud is far more expensive than reviewing a false alarm. How should the team set the model's decision threshold?
choices:
  - text: Choose the threshold on the validation precision-recall curve that maximizes recall while keeping daily alerts within the review capacity
    correct: true
  - text: Keep the default 0.5 threshold
    why: The default ignores both the class imbalance and the business costs.
  - text: Choose the threshold with the highest accuracy
    why: With rare fraud, maximum accuracy usually flags almost nothing.
  - text: Retrain with more epochs instead of changing the threshold
explanation: The threshold turns scores into decisions, so it should reflect error costs and operational capacity, measured on validation data.
```

## Case 2: a RAG support assistant

**Requirements**: answer customer questions from 40,000 product manuals and support articles with
citations; documents change daily; no personal data in answers; cost per conversation tracked by
product line.

| Domain | Decision | Why |
|---|---|---|
| Data | Macie scan and masking of personal data in articles before ingestion | Knowledge bases return what they index |
| Data | Foundation model parsing for scanned manuals; hierarchical chunking; metadata (product, version, language) | Tables and long procedures stay retrievable; filters narrow results |
| Data | Event-driven document ingestion | Daily changes appear within minutes |
| Develop | A mid-size model chosen by knowledge base evaluations (context relevance, faithfulness, correctness) and cost | The smallest model that meets quality targets |
| Develop | Prompt Management versions with a citation-required system prompt | Reviewable, reversible prompt changes |
| Deploy | Retrieve-and-generate with reranking and metadata filters; guardrail version with PII masking, denied topics and grounding checks | Fewer, better chunks and safe answers |
| Deploy | Pipeline that runs the evaluation set on every prompt or model change | Regressions are caught before release |
| Operate | Invocation logs with request metadata, token metrics, guardrail metrics and user feedback | Quality, safety and cost per product line |
| Operate | Application inference profiles tagged by product line; prompt caching for the system prompt | Cost allocation and lower token spend |

## Case 3: an order operations agent

**Requirements**: an agent answers order questions and can issue refunds up to USD 200; refunds
above that need a human; each customer may only see their own orders; every action must be
traceable.

| Domain | Decision | Why |
|---|---|---|
| Develop | A tool-capable model with clear tool descriptions; evaluation scenarios for tool selection and refusals | Agents fail mostly on tool choice and boundaries |
| Deploy | AgentCore Runtime with one session per conversation; Memory for conversation state | Isolation and continuity |
| Deploy | Order and refund APIs behind an AgentCore Gateway as MCP tools; AgentCore Identity passes the customer's OAuth token | Customers only reach their own orders |
| Operate | Cedar policy at the gateway forbidding refunds above 200; higher amounts go to a human queue | The limit holds whatever the model decides |
| Operate | Guardrails on user input and screened tool output; iteration and token limits | Prompt injection and runaway loops |
| Operate | Observability traces, online evaluations and CloudTrail for every tool call | Debugging, quality and audit |

```question
id: ex-q-case-agent-limit
domain: operate
prompt: In the order agent, testers trick the model into "approving" a USD 900 refund by claiming to be a manager. What is the most reliable control?
choices:
  - text: A policy enforced at the tool gateway (or in the refund API) that forbids refunds above USD 200 regardless of what the model requests, with higher amounts routed to a human
    correct: true
  - text: A stronger system prompt that says never to refund more than USD 200
    why: Prompts help, but a manipulated model can still ignore them.
  - text: A lower temperature
  - text: A larger model
    why: Larger models can also be manipulated; limits must be enforced outside the model.
explanation: Hard business limits belong in deterministic controls that the model can't talk its way past.
```

```card
id: ex-c-fraud-blueprint
front: Outline a real-time fraud detection design on AWS.
back: Kinesis Data Streams and Managed Service for Apache Flink compute recent-activity features into the Feature Store online store; Firehose lands raw data in S3; Glue with Data Quality builds training sets; a SageMaker Pipeline trains XGBoost with imbalance handling, evaluates PR AUC and registers the model; approval triggers a canary deployment to a multi-AZ real-time endpoint; data capture feeds drift alarms; KMS, VPC endpoints and least-privilege roles protect it.
```

```card
id: ex-c-agent-controls
front: Which controls keep a customer-facing agent within its limits?
back: User-scoped tool access (AgentCore Identity with the user's token), tools behind a gateway with Cedar policies for hard limits, human approval for high-impact actions, guardrails on input and screened tool output, iteration and token caps, and traces, online evaluations and CloudTrail for every action.
```

```reflect
prompt: "Pick one of the three cases and change one requirement - for example, the fraud model may answer within 5 seconds instead of 100 ms, or the assistant must run without internet access. Which design choices change, and which stay?"
answer: "With 5 seconds, the fraud model could use serverless or asynchronous processing only if bursts allow it, but a real-time endpoint usually remains; features could come from a slower store. Without internet access, the assistant needs VPC interface endpoints for Bedrock runtime and agent runtime, an S3 gateway endpoint, private connectivity for document sources, and policies requiring those endpoints; the models, knowledge base and guardrails stay the same."
```
