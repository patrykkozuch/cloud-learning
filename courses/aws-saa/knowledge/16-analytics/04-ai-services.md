---
title: AI and generative AI services
minutes: 25
objectives:
  - Match managed AI services to vision, document, language, speech and recommendation problems
  - Decide when to build custom models with SageMaker AI and when to use Amazon Bedrock
  - Combine AI services into serverless processing pipelines
key_points:
  - Prefer a managed AI service to a custom model when one solves the problem — no data science or servers needed
  - Rekognition analyzes images and video, Textract extracts text, forms and tables from documents, Comprehend finds entities, sentiment and personal data in text
  - Transcribe turns speech into text, Polly text into speech, Translate translates, Lex builds chatbots, Personalize recommends
  - SageMaker AI builds, trains and hosts custom models; Bedrock gives API access to foundation models, with Knowledge Bases for answers from your own documents and Guardrails for safety
  - Several services no longer take new customers — Forecast, Fraud Detector, Kendra — so new designs use their successors
pretest: [ai-textract-forms, ai-personalize-recs]
---

## Start with a managed service

Before training a model, check whether an AWS AI service already does the job. These services
are pre-trained, called through an API, scale automatically and are paid per use — no data
scientists, GPUs or servers. Exam questions that ask for the **least operational overhead**
usually want one of them.

| Problem | Service | What it does |
|---|---|---|
| Images and video | **Amazon Rekognition** | Objects, scenes, text, faces (compare and search), unsafe content and protective equipment, in images and stored video; **Custom Labels** for your own objects |
| Documents | **Amazon Textract** | Printed and handwritten text, **forms** (key-value pairs), **tables**, answers to queries; specialized APIs for invoices, receipts and identity documents |
| Text | **Amazon Comprehend** | Language, entities, key phrases, **sentiment**, **personal data (PII) detection and redaction**, custom classifiers; **Comprehend Medical** for clinical text |
| Speech to text | **Amazon Transcribe** | Transcripts with speaker labels, custom vocabularies, **PII redaction**; **Call Analytics** for contact centers |
| Text to speech | **Amazon Polly** | Lifelike voices in many languages, controlled with SSML |
| Translation | **Amazon Translate** | Real-time and batch translation with custom terminology |
| Chatbots | **Amazon Lex** | Voice and text conversations with intents and slots, fulfilled by Lambda; powers bots in Amazon Connect |
| Recommendations | **Amazon Personalize** | Real-time personalized recommendations and rankings from user interactions |

Some older services no longer accept new customers, so new designs use their successors:
**Amazon Forecast** (closed since July 2024) → time-series forecasting in **SageMaker Canvas**;
**Amazon Fraud Detector** (closed since November 2025) → custom models in **SageMaker AI**;
**Amazon Kendra** and **Amazon Q Business** (closed since July 2026) → **Bedrock Knowledge Bases**
or the Quick suite for search and answers over company documents.

:::exam Exam tip
Read for the input and the output. Scanned forms or tables → **Textract** (not Rekognition,
which finds text in photos but not form structure). Opinions or personal data in text →
**Comprehend**. Audio to text → **Transcribe**; text to audio → **Polly**. Conversational bot →
**Lex**. "Customers who bought this also bought" → **Personalize**. Inappropriate images →
**Rekognition** content moderation.
:::

:::note What the exam lists
The exam guide names Comprehend, Lex, Polly, Rekognition, SageMaker AI, Textract, Transcribe and
Translate. Personalize and Bedrock aren't on its list, but they show up in many real designs, so
this lesson covers them briefly.
:::

## Pipelines of AI services

AI services combine well with S3 events, Step Functions and Lambda into serverless pipelines:

```mermaid
flowchart LR
  up[Claim form uploaded<br/>to S3] --> eb[EventBridge]
  eb --> sf[Step Functions workflow]
  sf --> tx[Textract:<br/>fields and tables]
  tx --> cp[Comprehend:<br/>detect and redact PII]
  cp --> db[(DynamoDB:<br/>claim record)]
  sf -->|low confidence| review[Manual review queue]
```

Each step is paid per call, and the workflow scales from ten claims a day to ten thousand
without changes. Personal data can be redacted before anything is stored, and the services keep
data in the Region you call, encrypted with KMS and reachable through interface VPC endpoints.

```question
id: ai-support-calls
type: multi
prompt: >-
  A company records 20,000 customer support calls a day as audio files in Amazon S3. Managers want
  a daily report of customer sentiment by product, and the stored transcripts must not contain
  credit card numbers or other personal data. Which TWO services should a solutions architect use
  with the LEAST development effort? (Choose TWO.)
choices:
  - text: Amazon Transcribe, with PII redaction, to create the transcripts
    correct: true
  - text: Amazon Comprehend to detect the sentiment and the products mentioned in each transcript
    correct: true
  - text: Amazon Polly to convert the calls to text
    why: Polly converts text to speech, not speech to text.
  - text: Amazon Rekognition to analyze the recordings
    why: Rekognition analyzes images and video, not speech.
  - text: A custom speech recognition model trained in Amazon SageMaker AI
    why: Far more effort than the pre-trained services.
explanation: >-
  Transcribe produces redacted transcripts (Call Analytics even adds sentiment per speaker), and
  Comprehend extracts sentiment and entities; the results can be queried with Athena and shown in
  Quick Sight.
```

## Custom models with SageMaker AI

When no managed service fits — your own fraud patterns, demand curves or defect images —
**Amazon SageMaker AI** (called Amazon SageMaker until 2024) covers the machine learning
lifecycle:

- **Notebooks and Studio** to explore data and write code; **SageMaker Canvas** builds models,
  including forecasts, without code.
- **Training jobs** on managed instances — **Managed Spot Training** cuts training costs by up
  to 90 % for jobs that checkpoint.
- **Inference**: real-time endpoints with auto scaling, **serverless inference** for spiky
  traffic, **asynchronous inference** for large payloads and long processing, and **batch
  transform** for whole datasets.
- **JumpStart** offers pre-trained models to fine-tune and deploy.

The wider **Amazon SageMaker** platform, with **Unified Studio**, brings data, analytics and AI
tools together in one place.

## Generative AI with Amazon Bedrock

**Amazon Bedrock** is a serverless API to **foundation models** — large language and image
models from Amazon (Nova) and other providers such as Anthropic, Meta and Mistral AI. You pay per
token or reserve throughput, and your prompts and data aren't used to train the base models.

- **Knowledge Bases** implement **retrieval-augmented generation (RAG)**: documents from S3 and
  other sources are split, embedded and stored in a vector store (OpenSearch Serverless, Aurora
  PostgreSQL, S3 Vectors and others), and the model answers from the relevant passages, with
  citations. No model training needed.
- **Guardrails** filter harmful content, block denied topics, redact personal data and detect
  prompt attacks, for any model.
- **Model customization** fine-tunes a model on your examples when prompting isn't enough.
- **AgentCore** runs AI agents — models that call tools and APIs to complete tasks — securely
  and at scale.

```card
id: c-ai-pick
front: Rekognition, Textract or Comprehend?
back: Rekognition — images and video (objects, faces, unsafe content, text in photos). Textract — documents (text, handwriting, forms, tables, invoices, IDs). Comprehend — meaning of text (sentiment, entities, key phrases, PII).
```

```card
id: c-ai-voice
front: Transcribe, Polly, Translate or Lex?
back: Transcribe — speech to text (with PII redaction, Call Analytics). Polly — text to speech. Translate — text from one language to another. Lex — a conversational bot that understands intents in voice or text.
```

```card
id: c-bedrock-vs-sagemaker
front: Bedrock or SageMaker AI?
back: Bedrock — use existing foundation models through an API, ground them in your documents with Knowledge Bases, protect them with Guardrails; no infrastructure. SageMaker AI — build, train and host your own models on data only you have, with full control.
```

```reflect
prompt: >-
  An online retailer wants a help assistant on its website that answers questions about orders and
  return policies in the customer's language, from the policy documents the support team keeps in
  S3. What would you build, and what would you avoid?
answer: >-
  A Bedrock-based assistant: a Knowledge Base over the policy documents in S3 gives grounded
  answers with citations (RAG), a tool or agent calls the order API for order status, and
  Guardrails block off-topic requests and personal data leaks. Most foundation models answer in
  the customer's language directly; Translate can help for languages the model handles poorly.
  Avoid training a custom language model in SageMaker AI: it costs far more and goes stale
  whenever the policies change, while a Knowledge Base only needs a re-sync. Kendra and Q Business
  no longer take new customers, so they're not options for a new design.
```
