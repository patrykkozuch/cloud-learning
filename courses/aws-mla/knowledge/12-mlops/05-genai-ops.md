---
title: Releasing generative AI applications
minutes: 25
objectives:
  - Version prompts, model choices, retrieval settings and agent configurations as release artifacts
  - Gate releases on automated evaluations with test sets and LLM-as-a-judge scoring
  - Automate fine-tuning, custom model deployment and agent deployment
  - Keep knowledge bases current and plan for model lifecycle changes
key_points:
  - "Prompts, model IDs, inference parameters, retrieval settings, guardrails and agent tools are versioned configuration, released through a pipeline like code"
  - "Bedrock Prompt Management creates immutable prompt versions; production references a version, never the draft"
  - "An evaluation gate runs a fixed test set through the candidate (Bedrock evaluations, RAG evaluations, AgentCore Evaluations or your own judge) and blocks regressions in quality, safety, latency and cost"
  - "Knowledge bases stay current through scheduled or event-driven ingestion; changing the embedding model means building and evaluating a new index"
  - "Foundation models move from Active to Legacy to end of life; a migration is a release with evaluation and a staged rollout"
pretest: [mo-prompt-versioning, mo-eval-gate]
labs: [genai-evaluation]
---

A generative AI application can change behavior without a single line of code changing: a
prompt edit, a new model ID, a different number of retrieved chunks. Each of those is a release
and deserves the same discipline as a model release.

| Component | Example | Versioned as |
|---|---|---|
| Prompt template | System prompt, examples, variables | Prompt Management version, or a file in Git |
| Model choice | Model ID or inference profile, service tier | Configuration (Systems Manager Parameter Store) |
| Inference parameters | Temperature, maximum tokens, output schema | Configuration |
| Retrieval settings | Knowledge base, number of results, search type, reranker, filters | Configuration |
| Guardrail | Guardrail ID and version | Guardrail version |
| Agent | Code, tools, policies | AgentCore Runtime version, gateway targets, Cedar policies |
| Customized model | Fine-tuned model ARN | Bedrock custom model, or a Model Registry version |

## Prompt versions

In **Bedrock Prompt Management**, you edit a draft and publish immutable **versions**. The
application calls Converse with the version's ARN and fills in the variables:

```python
import boto3

agent = boto3.client("bedrock-agent")
runtime = boto3.client("bedrock-runtime")

version = agent.create_prompt_version(
    promptIdentifier=prompt_id,
    description="Shorter answers that cite the source document",
)
response = runtime.converse(
    modelId=version["arn"],  # the prompt version, which also names the model
    promptVariables={"question": {"text": user_question}},
)
```

Promoting a prompt is then a configuration change from one version ARN to another, which can be
reviewed, tested and reversed. To roll it out gradually, ship the new setting with a new
**Lambda version** (or container image) and let **CodeDeploy** shift traffic in canary or linear
steps, rolling back automatically when CloudWatch alarms fire. Parameter Store holds settings that
change without a deployment. (AWS AppConfig offers gradual configuration rollouts too, but it is
outside the exam's scope.)

```question
id: mo-q-config-rollout
prompt: A Lambda-based assistant reads its model ID and prompt version ARN from environment variables. The team wants 10% of requests to use a new model first, then all requests, with automatic rollback if error alarms fire. What should it use?
choices:
  - text: Publish a Lambda version with the new settings and let CodeDeploy shift the alias with a canary deployment monitored by CloudWatch alarms
    correct: true
  - text: Edit the function's environment variables in place
    why: That switches all traffic at once, with no automatic rollback.
  - text: A new CloudFormation stack for each model
    why: That redeploys infrastructure and doesn't split traffic.
  - text: Amazon Inspector
explanation: CodeDeploy's canary and linear configurations for Lambda aliases shift traffic in steps and roll back when a monitored alarm goes into ALARM state.
```

## Evaluation gates

```mermaid
flowchart LR
  CH[Change to prompt,<br/>model or retrieval] --> RUN[Run the test set<br/>through the candidate]
  RUN --> SC[Score quality, safety,<br/>format, latency, cost]
  SC --> G{At least as good<br/>as the baseline?}
  G -- yes --> REL[Release with<br/>canary or A/B test]
  G -- no --> BL[Block and report]
```

A good test set is versioned and grows over time: golden questions with reference answers,
questions whose answers require specific source documents, adversarial prompts (injection,
off-topic, toxic), format checks for structured outputs, and real failures from production.

| Tool | Evaluates |
|---|---|
| Bedrock model evaluation jobs | Model or application responses with LLM-as-a-judge metrics (correctness, completeness, faithfulness, harmfulness and others), programmatic metrics or human reviewers |
| Bedrock RAG evaluation jobs | Retrieval only (context relevance and coverage) or retrieve-and-generate |
| Bring your own responses | Outputs from any application, scored by the same judges |
| AgentCore Evaluations | Agent sessions, tool use and goal completion, on demand or online |
| Deterministic checks | JSON schema validity, required citations, banned phrases, token counts |

Gate on cost and latency too: a prompt that doubles input tokens doubles the bill.

## Automating customized models and agents

- **Fine-tuning pipeline**: prepare and redact data, start a model customization job, evaluate
  the result against the base model and the current custom model, then create an on-demand
  custom model deployment (or Provisioned Throughput) and switch configuration gradually.
- **SageMaker AI**: fine-tune with training jobs, register versions in Model Registry, and deploy
  as inference components; adapters for many tenants share one base model.
- **Agents**: CI builds the agent image and pushes it to ECR, updates the AgentCore runtime
  (creating a version), runs evaluations against a test endpoint, and then moves the production
  endpoint to that version. CloudFormation can manage AgentCore resources.

## Keeping knowledge current

| Need | Automation |
|---|---|
| Regular refresh | EventBridge Scheduler starts `StartIngestionJob` for each data source |
| Near-real-time changes | S3 events trigger a function that calls `IngestKnowledgeBaseDocuments` or `DeleteKnowledgeBaseDocuments` |
| Managed knowledge bases | Scheduled syncs configured on the connector |
| Failed documents | Alarm on ingestion job statistics such as failed document counts |
| New embedding model | Build a new knowledge base, ingest everything, evaluate retrieval, switch configuration, then retire the old one |

```question
id: mo-q-reembed
prompt: A team wants to move its knowledge base to a better embedding model. What is the safe approach?
choices:
  - text: Build a new knowledge base with the new model, ingest all documents, compare retrieval on the test set, then switch the application's configuration
    correct: true
  - text: Change the embedding model of the existing index in place
    why: Existing vectors were produced by the old model and can't be compared with new query embeddings.
  - text: Ingest only new documents with the new model into the same index
    why: Vectors from different models live in different spaces, so mixed search results are meaningless.
  - text: Increase the number of retrieved results instead
explanation: An embedding model change is a full re-index, so treat it like a blue/green release with an evaluation gate.
```

## Model lifecycle

Bedrock models move from **Active** to **Legacy** to **end of life**, with notice. Keep model IDs
and inference profiles in configuration rather than code, track the lifecycle dates of every
model you use, and migrate early: evaluate candidates on your test set, adapt prompts, then roll
out with a canary or A/B test while the old model is still available as a fallback.

```card
id: mo-c-genai-release-artifacts
front: Which parts of a generative AI application should be versioned and released through a pipeline?
back: Prompt templates (Prompt Management versions or Git), model IDs and inference profiles, inference parameters, retrieval settings, guardrail versions, agent code, tools and policies, and customized model ARNs.
```

```card
id: mo-c-genai-eval-gate
front: What goes into an evaluation gate for a generative AI release?
back: A versioned test set (golden answers, source-dependent questions, adversarial prompts, format checks, past failures) scored with LLM-as-a-judge, RAG and deterministic metrics, plus latency and token cost, compared with the current baseline before release.
```

```reflect
prompt: "Product managers want to change the system prompt of a customer-facing RAG assistant weekly. Design a release process that lets them do so safely."
answer: "Prompts live in Prompt Management (or Git) and each change creates a new version. Publishing a version starts a pipeline that runs the versioned test set through the assistant with the new version, scoring correctness, faithfulness, harmfulness, citation and format checks, latency and token cost against the current version. If it is at least as good, a CodeDeploy canary (new Lambda version with the new version ARN) rolls it out gradually with alarms on error rate, guardrail interventions and user feedback; otherwise the pipeline reports the failing cases. The previous version ARN stays available for an immediate rollback."
```
