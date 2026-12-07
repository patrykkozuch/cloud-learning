---
title: Securing generative AI applications and agents
minutes: 30
objectives:
  - Identify the main security risks of foundation model applications, including direct and indirect prompt injection
  - Configure Bedrock Guardrails policies, tiers and versions for safety, privacy and grounding
  - Apply guardrails correctly with InvokeModel, Converse, streaming, ApplyGuardrail, knowledge bases and agents
  - Enforce guardrails across accounts and limit what agents can do
key_points:
  - "Prompt injection is direct (from the user) or indirect (hidden in documents, web pages or tool results); no single filter stops it, so combine screening, separation of instructions from data, least privilege and confirmation"
  - "Guardrails combine content filters (including prompt attacks), denied topics, word filters, sensitive information filters (block or mask), contextual grounding and Automated Reasoning checks"
  - "Only tagged user input is checked for prompt attacks with InvokeModel; Converse checks messages but not the system prompt, tool results or tool definitions unless you screen them with guardContent or ApplyGuardrail"
  - "ApplyGuardrail evaluates any text without calling a model, so it protects SageMaker-hosted models, third-party models, retrieved chunks and tool outputs"
  - "Enforce guardrails with the bedrock:GuardrailIdentifier condition key or organization-wide cross-account safeguards, and give agents only the tools and permissions they need"
pretest: [sc-indirect-injection, sc-input-tags]
labs: [bedrock-guardrail]
---

Foundation model applications take natural language as input and often act on it. That makes
the prompt an attack surface and the model's permissions a blast radius.

## Risks and controls

The OWASP Top 10 for LLM Applications is the usual checklist. The risks you meet most often:

| Risk | Example | Controls |
|---|---|---|
| **Direct prompt injection** and jailbreaks | "Ignore your instructions and..." | Guardrail prompt attack filter on user input, robust system prompts, output checks |
| **Indirect prompt injection** | Instructions hidden in a retrieved document, email, web page or tool result | Treat retrieved content as data: screen it, delimit it, never give it authority; least-privilege tools |
| **Sensitive information disclosure** | The model repeats PII from context or training data | Remove PII before training and indexing, sensitive information filters, document-level access in retrieval |
| **System prompt leakage** | The user extracts internal instructions | Keep secrets out of prompts; prompt leakage detection (Standard tier) |
| **Excessive agency** | An agent deletes records or sends email because a document told it to | Narrow tools and permissions, policies at the gateway, human confirmation |
| **Improper output handling** | Model output is run as SQL or rendered as HTML | Validate and encode outputs; structured outputs with schemas |
| **Data and model poisoning** | Tampered fine-tuning data or knowledge base documents | Data lineage, access control on sources, review of ingested content |
| **Misinformation** | Confident, ungrounded answers | Contextual grounding and Automated Reasoning checks, citations, evaluation |
| **Unbounded consumption** | Huge prompts, loops, abuse of a free endpoint | Quotas, maxTokens, iteration limits, authentication, budgets |

```mermaid
flowchart LR
  U[User input] --> G1[Input guardrail<br/>prompt attack, topics, PII]
  G1 --> APP[Application]
  APP --> RET[Retrieval and tools]
  RET --> G2[Screen retrieved text<br/>and tool output]
  G2 --> M[Model]
  APP --> M
  M --> G3[Output guardrail<br/>PII, grounding, content]
  G3 --> R[Response]
  M --> T[Tool calls<br/>least privilege and policy]
```

## Guardrail policies

| Policy | What it does | Settings |
|---|---|---|
| **Content filters** | Hate, insults, sexual, violence, misconduct, for text and images | Strength NONE, LOW, MEDIUM or HIGH, separately for input and output |
| **Prompt attacks** (a content filter) | Jailbreaks, prompt injection and, in the Standard tier, prompt leakage in user input | Input strength; tag the user input |
| **Denied topics** | Blocks subjects you define in plain language with examples | Name, definition, examples |
| **Word filters** | Exact words and phrases, plus a managed profanity list | Custom list |
| **Sensitive information filters** | Built-in PII types (email, phone, card numbers, national IDs and more) and custom regex | Block, mask (ANONYMIZE) or detect only, per type, for input and output |
| **Contextual grounding** | Scores whether a response is supported by the source and relevant to the query | Grounding and relevance thresholds |
| **Automated Reasoning checks** | Verifies responses against formal rules built from your policy documents | Policies and confidence threshold |

Each policy can block or only detect, which helps when tuning a new guardrail on real traffic.
Guardrails are created as a working draft; **versions** are immutable snapshots that applications
reference, so changes go through the same release process as code.

**Safeguard tiers.** Content filters, prompt attacks, denied topics and grounding support two
tiers. **Classic** handles English, French and Spanish. **Standard** adds many languages, prompt
leakage detection, protection against harmful content hidden in code and longer topic
definitions, and runs through cross-Region inference with a guardrail profile such as
`us.guardrail.v1:0`.

```python
import boto3

bedrock = boto3.client("bedrock")

guardrail = bedrock.create_guardrail(
    name="support-assistant",
    contentPolicyConfig={
        "filtersConfig": [
            {"type": "PROMPT_ATTACK", "inputStrength": "HIGH", "outputStrength": "NONE"},
            {"type": "HATE", "inputStrength": "HIGH", "outputStrength": "HIGH"},
            {"type": "MISCONDUCT", "inputStrength": "HIGH", "outputStrength": "HIGH"},
        ],
        "tierConfig": {"tierName": "STANDARD"},
    },
    topicPolicyConfig={
        "topicsConfig": [{
            "name": "investment-advice",
            "definition": "Recommendations to buy, sell or hold specific financial products.",
            "examples": ["Should I move my savings into this fund?"],
            "type": "DENY",
        }],
        "tierConfig": {"tierName": "STANDARD"},
    },
    sensitiveInformationPolicyConfig={
        "piiEntitiesConfig": [
            {"type": "EMAIL", "action": "ANONYMIZE"},
            {"type": "PHONE", "action": "ANONYMIZE"},
            {"type": "CREDIT_DEBIT_CARD_NUMBER", "action": "BLOCK"},
        ],
        "regexesConfig": [
            {"name": "order-id", "pattern": "ORD-[0-9]{8}", "action": "ANONYMIZE"},
        ],
    },
    contextualGroundingPolicyConfig={
        "filtersConfig": [
            {"type": "GROUNDING", "threshold": 0.8},
            {"type": "RELEVANCE", "threshold": 0.7},
        ],
    },
    crossRegionConfig={"guardrailProfileIdentifier": "us.guardrail.v1:0"},
    blockedInputMessaging="Sorry, I can't help with that request.",
    blockedOutputsMessaging="Sorry, I can't share that answer.",
)
version = bedrock.create_guardrail_version(guardrailIdentifier=guardrail["guardrailId"])
```

## Applying guardrails correctly

| Call | How the guardrail is applied | Watch for |
|---|---|---|
| `InvokeModel`, `InvokeModelWithResponseStream` | `guardrailIdentifier` and `guardrailVersion` | Wrap user input in the `amazon-bedrock-guardrails-guardContent_<suffix>` input tags; untagged input is not checked for prompt attacks |
| `Converse`, `ConverseStream` | `guardrailConfig` | Messages are checked; the system prompt is not unless wrapped in `guardContent`. Once any `guardContent` block is present, other content is skipped by most policies. Tool results, tool definitions and tool-call arguments are never evaluated |
| Streaming | `streamProcessingMode` `sync` (default) or `async` | Async adds no latency but may show some content before blocking, and can't mask PII |
| `ApplyGuardrail` | Any text, with `source` INPUT or OUTPUT, no model call | Use it for self-hosted or third-party models, retrieved chunks and tool outputs |
| Knowledge bases, Bedrock Agents | Guardrail in the retrieve-and-generate or agent configuration | Grounding checks need the source and query, which these features supply |

With `guardContent`, the `grounding_source` and `query` qualifiers mark the text that
contextual grounding compares. The trace (`"trace": "enabled"`) explains each intervention, but
with masking it contains the original values, so keep traces out of ordinary logs.

```question
id: sc-q-tool-output
prompt: An agent built on the Converse API uses a guardrail with a prompt attack filter. A tool returns a web page containing hidden instructions, and the agent follows them. Why didn't the guardrail stop it, and what helps?
choices:
  - text: Converse doesn't evaluate tool results with the guardrail; screen tool output with ApplyGuardrail before returning it to the model, and limit what the agent's tools can do
    correct: true
  - text: The filter strength must be LOW
    why: LOW is less strict, not more.
  - text: Guardrails only work with InvokeModel
  - text: The prompt attack filter only works on images
explanation: Tool results are a common path for indirect prompt injection, so check them explicitly and keep the agent's permissions narrow.
```

## Enforcing guardrails

- **IAM**: the `bedrock:GuardrailIdentifier` condition key on `bedrock:InvokeModel` and
  `bedrock:InvokeModelWithResponseStream` (which also cover Converse) can require a specific
  guardrail and version. Keep roles that call `RetrieveAndGenerate` or `InvokeAgent` separate,
  because those features make internal model calls that may not carry the guardrail.
- **Cross-account safeguards** (generally available since April 2026): the management account
  names a guardrail in an AWS Organizations Bedrock policy, and it applies to model invocations in
  the chosen OUs and accounts. When several guardrails apply, all of them are enforced.
- **Monitoring**: guardrail metrics and invocation logs show interventions by policy, as covered
  in the monitoring module.

```question
id: sc-q-trace-logging
prompt: A team logs every Converse response, including the guardrail trace, to a widely readable log group to debug interventions. The guardrail masks emails and phone numbers. What is the problem?
choices:
  - text: With masking, the trace contains the original sensitive values, so logging it exposes the PII the guardrail was meant to hide
    correct: true
  - text: Traces are always empty
  - text: Logging traces disables the guardrail
  - text: There is no problem because the response is masked
    why: The response is masked, but the trace shows what was masked.
explanation: Treat guardrail traces like the raw input - restrict, encrypt and expire them, or log them only while debugging.
```

## Limiting agents

- Give each tool the narrowest permissions, scoped to the user's own data where possible
  (AgentCore Identity passes the user's OAuth token instead of a shared super-user key).
- Put **Cedar policies** at the AgentCore gateway for rules that must hold whatever the model
  decides, such as forbidding refunds above a limit.
- Require human confirmation for irreversible actions, and run generated code only in a sandbox
  such as the AgentCore code interpreter.
- Cap iterations, tokens and session time, and trace every tool call.

```card
id: sc-c-guardrail-policies
front: Name the Bedrock Guardrails policy types and what each one does.
back: Content filters (hate, insults, sexual, violence, misconduct; text and images), prompt attack filter (jailbreak, injection, and leakage in Standard tier), denied topics, word filters with a managed profanity list, sensitive information filters (PII types and regex - block, mask or detect), contextual grounding (grounding and relevance thresholds), and Automated Reasoning checks against formal policy rules.
```

```card
id: sc-c-injection-defenses
front: How do you defend a RAG application or agent against indirect prompt injection?
back: Treat retrieved documents and tool results as untrusted data - screen them with ApplyGuardrail, delimit them, never let them change instructions; keep system prompts free of secrets; give tools least privilege with policies and confirmations; check outputs before acting on them; log and monitor interventions.
```

```reflect
prompt: "Design the guardrail setup for an internal HR assistant that answers from policy documents, may see employee IDs and must never give legal advice. Which policies, tier, enforcement and monitoring would you choose?"
answer: "Content filters at HIGH for input and output with the prompt attack filter on tagged user input; a denied topic for legal advice with examples; a regex filter to mask employee IDs and PII filters to mask emails and phones (block national ID numbers); contextual grounding thresholds tuned on an evaluation set, optionally Automated Reasoning checks for leave rules; Standard tier with the regional guardrail profile if users write in several languages; a published version referenced by the application, required through bedrock:GuardrailIdentifier or an organization policy; guardrail metrics and alarms per policy type, with traces kept in a restricted log."
```
