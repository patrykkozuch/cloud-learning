---
title: Managed AI services
minutes: 25
objectives:
  - Match common vision, document, language and speech tasks to Amazon Rekognition, Textract, Comprehend, Transcribe, Translate, Polly and Lex
  - Use the customization each service offers before reaching for a custom model
  - Chain AI services into pipelines and know when to move to SageMaker AI or Bedrock
  - Know which older AI services no longer accept new customers and what replaces them
key_points:
  - "Textract reads documents (text, forms, tables, queries, invoices, IDs); Rekognition analyzes images and video (labels, faces, text, moderation, Custom Labels)"
  - "Comprehend handles text (entities, key phrases, sentiment, language, PII, custom classification and entity recognition); Comprehend Medical extracts medical entities and PHI"
  - "Transcribe converts speech to text (custom vocabularies, speaker diarization, PII redaction, Call Analytics); Translate translates (custom terminology, parallel data); Polly speaks; Lex builds bots"
  - "Bedrock Data Automation extracts structured output from documents, images, audio and video; Personalize recommends; SageMaker Canvas replaces Amazon Forecast for new users"
  - "Customize the service first (Custom Labels, custom classifiers, custom vocabularies, terminology, adapters); move to a custom model only when that is not enough"
pretest: [ap-transcribe-call-analytics, ap-comprehend-custom]
---

AWS AI services are pre-trained models behind an API. You send an image, a document, a
recording or text and get a structured answer back, without choosing algorithms or managing
infrastructure. When one fits the task, it is usually the fastest and cheapest path, and the
exam expects you to recognize those cases.

## The catalog by input

| Input | Service | What it does |
|---|---|---|
| Documents (scans, PDFs) | **Amazon Textract** | OCR, forms (key-value pairs), tables, layout, signatures, *queries* ("What is the policy number?"), invoices and receipts (AnalyzeExpense), identity documents (AnalyzeID), lending packages |
| Images and video | **Amazon Rekognition** | Objects and scenes, faces (detect, compare, search), text in images, content moderation, PPE detection, face liveness; **Custom Labels** for your own classes |
| Text | **Amazon Comprehend** | Language, entities, key phrases, sentiment and targeted sentiment, syntax, PII detection, toxicity; **custom classification** and **custom entity recognition** |
| Medical text | **Amazon Comprehend Medical** | Medical conditions, medications, tests and PHI, linked to ICD-10-CM, RxNorm and SNOMED CT |
| Speech | **Amazon Transcribe** | Batch and streaming speech to text, speaker diarization, language identification, PII redaction; **Call Analytics** adds sentiment, issues and summaries |
| Text to translate | **Amazon Translate** | Real-time and batch translation, custom terminology, parallel data, formality and profanity settings |
| Text to speak | **Amazon Polly** | Lifelike speech, SSML, pronunciation lexicons, speech marks |
| Conversations | **Amazon Lex** | Chatbots and voice bots with intents and slots, fulfilled by Lambda |
| Any mix of media | **Amazon Bedrock Data Automation** | Structured output from documents, images, audio and video, with *blueprints* for custom fields |
| User behavior | **Amazon Personalize** | Real-time and batch recommendations, related items, personalized ranking |
| Health records | **AWS HealthLake** | A FHIR data store for health data with built-in medical NLP |

## Customize before you build

Most services can be adapted to your vocabulary or classes without ML expertise:

| Need | Customization |
|---|---|
| Your own image classes or objects | Rekognition **Custom Labels** (a few hundred labeled images can be enough) |
| Your own text categories or entity types | Comprehend **custom classification** and **custom entity recognition** |
| Product names, jargon or drug names in speech | Transcribe **custom vocabulary**; a **custom language model** trained on domain text for deeper adaptation |
| Fixed translations of brand terms | Translate **custom terminology**; **parallel data** to adapt style |
| Pronunciation of names and acronyms | Polly **lexicons** and SSML |
| Better answers to your Textract queries on your documents | Textract **adapters** trained on your samples |

```question
id: ap-q-custom-vocabulary
prompt: Amazon Transcribe keeps misspelling the company's product names and some industry acronyms in support-call transcripts. What is the quickest fix?
choices:
  - text: Add a custom vocabulary with the product names and acronyms to the transcription jobs
    correct: true
  - text: Train a speech recognition model from scratch on SageMaker AI
    why: Possible, but months of work for a problem the service solves with a word list.
  - text: Post-process the transcripts with Amazon Translate
  - text: Switch to Amazon Polly
    why: Polly converts text to speech, the opposite direction.
explanation: A custom vocabulary tells Transcribe how to recognize specific words. If many domain terms appear in context, a custom language model trained on domain text improves accuracy further.
```

## Pipelines of services

AI services are building blocks. Typical chains, glued together with Lambda, Step Functions
or EventBridge:

```mermaid
flowchart LR
  subgraph Calls
    A[Recording in S3] --> T[Transcribe<br/>Call Analytics] --> C1[Comprehend<br/>entities, custom classes] --> D1[(Analytics)]
  end
  subgraph Documents
    P[Scanned form] --> X[Textract<br/>forms, tables, queries] --> C2[Comprehend<br/>PII detection] --> TR[Translate] --> D2[(Case system)]
  end
```

- Send **low-confidence** results to people for review (a confidence threshold on Textract or
  Rekognition output).
- Combine with **foundation models** when the task needs reasoning: Textract extracts the text,
  an FM on Bedrock summarizes or answers questions about it.
- Move to **SageMaker AI or Bedrock customization** when the service cannot reach the accuracy
  you need even after customization, when the classes are too specialized, or when cost at
  your volume favors a model you host.

```question
id: ap-q-doc-pipeline
type: multi
prompt: A company receives scanned German insurance forms. It must extract the filled-in fields, redact personal data and store an English version. Which TWO services are central to this pipeline, besides storage and orchestration?
choices:
  - text: Amazon Textract, to extract the fields from the scans
    correct: true
  - text: Amazon Comprehend, to detect PII entities for redaction
    correct: true
  - text: Amazon Polly
    why: Polly produces speech.
  - text: Amazon Rekognition Custom Labels
    why: Custom Labels classifies images; it doesn't extract form fields.
  - text: Amazon Personalize
explanation: Textract reads the forms, Comprehend finds PII so it can be redacted, and Amazon Translate (a third step) produces the English version.
```

## Services that changed

AWS retires services too, and the exam guide reflects the current portfolio:

| Service | Status | Use instead |
|---|---|---|
| Amazon Forecast | No new customers since July 2024 | Time-series forecasting in SageMaker Canvas, or DeepAR and other models on SageMaker AI |
| Amazon Fraud Detector, Amazon Lookout for Equipment | Closed to new customers in 2025 and being retired | Custom models on SageMaker AI (AWS suggests AutoGluon for fraud detection) |
| Amazon Kendra | No new customers since 30 July 2026 | Amazon Bedrock knowledge bases, including the fully managed knowledge base |
| Comprehend topic modeling, event detection and prompt safety classification | No new customers since 30 April 2026 | Foundation models on Bedrock; Bedrock Guardrails for prompt attacks |
| Rekognition streaming video events and batch image moderation | No new customers since 30 April 2026 | Rekognition Image APIs on extracted frames or S3 batches |

:::tip
When an exam answer names a service, check it against the task: Polly *speaks*, Transcribe
*listens*, Translate *translates*, Comprehend *understands text*, Textract *reads documents*,
Rekognition *sees*, Lex *converses*.
:::

```card
id: ap-c-textract-apis
front: Which Textract features match which documents?
back: DetectDocumentText for plain OCR; AnalyzeDocument for forms, tables, layout, signatures and queries; AnalyzeExpense for invoices and receipts; AnalyzeID for identity documents; asynchronous Start* APIs for multi-page PDFs.
```

```card
id: ap-c-ai-service-custom
front: How do you adapt Rekognition, Comprehend, Transcribe and Translate to your domain?
back: Rekognition Custom Labels; Comprehend custom classification and custom entity recognition; Transcribe custom vocabulary or custom language model; Translate custom terminology or parallel data.
```

```reflect
prompt: A hotel chain wants to analyze guest reviews in nine languages, find complaints about specific amenities, and read the hardest cases aloud in its call center training. Which services would you combine, and where would a custom model or an FM be worth it?
answer: "Translate (or Comprehend's multilingual support) to normalize the language, Comprehend targeted sentiment for amenities, or a Comprehend custom entity recognizer for hotel-specific amenities, and Polly to read selected reviews aloud. A foundation model on Bedrock is worth it for summarizing themes or drafting responses; a custom model is rarely needed here."
```
