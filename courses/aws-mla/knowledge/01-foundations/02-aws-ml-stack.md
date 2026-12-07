---
title: The AWS AI and ML stack
minutes: 25
objectives:
  - Place AWS AI services, Amazon Bedrock, SageMaker AI and ML infrastructure in layers, from least to most control
  - Map SageMaker AI capabilities to the phases of the ML lifecycle
  - Choose the layer that solves a problem with the least effort that still meets the requirements
  - Tell GPU, AWS Trainium, AWS Inferentia and Graviton instances apart
key_points:
  - "Four layers: AI services (pre-trained APIs), Amazon Bedrock (foundation models as a service), SageMaker AI (build, train and host your own models) and infrastructure (EC2, EKS, accelerators)"
  - Prefer the highest layer that meets the requirements; drop a layer only for control, accuracy on your data or cost
  - "Amazon SageMaker AI is the ML service (renamed from Amazon SageMaker in December 2024); the name Amazon SageMaker now covers a wider data and AI platform with SageMaker Unified Studio"
  - "Trainium (trn) is for training, Inferentia (inf) for inference, GPUs (g, p) for both, Graviton for cost-efficient CPU work"
  - "SageMaker JumpStart hosts open models on instances you choose; Bedrock serves models serverlessly through an API"
pretest: [fnd-textract-invoices, fnd-full-control]
---

AWS offers machine learning at several levels of abstraction. Higher layers do more for you;
lower layers give you more control. Most exam questions that ask for the solution with the
*least operational overhead* are really asking: which is the highest layer that still meets the
requirements?

```mermaid
flowchart TB
  A["AI services<br/>Comprehend · Rekognition · Textract · Transcribe · Translate · Polly · Lex · Personalize"]
  B["Generative AI<br/>Amazon Bedrock · Bedrock AgentCore"]
  C["ML platform<br/>Amazon SageMaker AI"]
  D["Infrastructure<br/>EC2 GPU, Trainium, Inferentia · EKS · ECS · AWS Batch"]
  A --> B --> C --> D
  E["Data services: S3 · Glue · EMR · Athena · Kinesis · Redshift · Lake Formation · OpenSearch"]
  E -.- C
  E -.- B
```

## Layer 1: AI services

Pre-trained models behind an API. You send text, an image, a document or audio and get a
result. No training data, no model to host.

| Service | What it does |
|---|---|
| Amazon Comprehend | Sentiment, entities, key phrases, language, PII detection, toxicity; custom classifiers and entity recognizers |
| Amazon Comprehend Medical | Medical entities, relationships and ontology codes in clinical text |
| Amazon Rekognition | Labels, faces, text in images, content moderation, video analysis; Custom Labels for your own classes |
| Amazon Textract | Text, forms, tables and queries from scanned documents; expense and ID analysis |
| Amazon Transcribe | Speech to text, with speaker diarization, custom vocabularies and PII redaction |
| Amazon Translate | Neural machine translation, with custom terminology |
| Amazon Polly | Text to speech |
| Amazon Lex | Conversational interfaces: intents, slots and bots |
| Amazon Personalize | Recommendations and personalized ranking from interaction data |
| AWS HealthLake | Stores and analyzes health data in FHIR format |

Some still learn from your data (Comprehend custom classification, Rekognition Custom Labels,
Personalize), but AWS chooses the algorithm and runs the training. The model selection module
looks at each service in more detail.

## Layer 2: Amazon Bedrock

Amazon Bedrock gives serverless API access to foundation models from Amazon (the Nova family and
Titan embeddings) and from other providers such as Anthropic, Meta, Mistral AI, Cohere,
DeepSeek and OpenAI's open-weight models. Around the models it adds what you need to build
applications:

- **Inference:** the Converse API, streaming, batch inference, cross-Region inference profiles,
  Provisioned Throughput, and service tiers that trade latency for price.
- **Grounding:** Knowledge Bases manage the retrieval-augmented generation (RAG) pipeline:
  ingestion, chunking, embedding, a vector store and retrieval. Since June 2026 a *Managed
  Knowledge Base* can also run the vector store and the data source connectors for you.
- **Customization:** supervised fine-tuning, reinforcement fine-tuning and distillation for
  supported models; Custom Model Import for open-weight models you customized elsewhere.
  (Deeper customization such as continued pre-training of Amazon Nova runs on SageMaker AI.)
- **Agents:** Amazon Bedrock AgentCore runs and operates agents built with any framework. The
  original Bedrock Agents, renamed *Bedrock Agents Classic*, stopped accepting new customers on
  30 July 2026, but the exam guide still lists it.
- **Safety and quality:** Guardrails, model evaluation (automatic, LLM-as-a-judge and human),
  Prompt Management.

You never see the instances. You pay per token on demand, at a discount for batch, or per
model unit per hour for Provisioned Throughput.

## Layer 3: Amazon SageMaker AI

SageMaker AI is the managed platform for building, training and hosting your own models. It
runs your code, or a built-in algorithm, in containers on instances you choose, and it provides
a tool for nearly every step of the lifecycle:

| Lifecycle phase | SageMaker AI capabilities |
|---|---|
| Prepare data | Processing jobs, Data Wrangler (inside SageMaker Canvas), Feature Store, Ground Truth labeling, Clarify bias reports |
| Build | Studio (JupyterLab, Code Editor), JumpStart, built-in algorithms, Canvas and AutoML |
| Train and tune | Training jobs, automatic model tuning (AMT), distributed training libraries, HyperPod clusters, Debugger, managed MLflow |
| Deploy | Real-time, serverless and asynchronous endpoints, batch transform, inference components, Inference Recommender |
| Operate (MLOps) | Pipelines, Model Registry, Projects, Model Monitor, Clarify, Model Cards, Model Dashboard, lineage tracking |

:::warning Features closed to new customers
On 30 July 2026 AWS stopped onboarding new customers to several SageMaker AI features:
**Ground Truth**, **Augmented AI (A2I)**, **Clarify**, **Debugger**, **Model Monitor**, the
**Mechanical Turk** workforce, Role Manager, Geospatial and Studio Lab. Accounts that already
used them keep full access, but no new features are planned. **Ground Truth Plus** ended on
30 June 2026. The MLA-C02 exam guide still lists the skills these features cover, so this
course teaches them, and each lesson also shows what AWS now recommends for new projects (for
example SHAP and plain bias-metric code instead of Clarify).
:::

:::note SageMaker AI or SageMaker?
In December 2024 AWS renamed the ML service **Amazon SageMaker AI**. The name **Amazon
SageMaker** now covers a wider data, analytics and AI platform, with SageMaker Unified Studio,
that includes SageMaker AI. The API, the SDK and the `sagemaker` namespaces are unchanged. The
exam guide says *SageMaker AI*.
:::

### JumpStart and Canvas

Two entry points inside SageMaker AI are easy to mix up with other layers:

- **SageMaker JumpStart** is a hub of pre-trained models (including open-weight LLMs) and
  solution templates. You deploy them to SageMaker AI endpoints on instances you choose,
  inside your VPC, and many can be fine-tuned with a few lines of code. Choose it when you need
  control that Bedrock's serverless API does not give, or a model Bedrock does not offer.
- **SageMaker Canvas** is no-code ML for analysts: import data, prepare it (Data Wrangler is
  built in), train with AutoML, predict, and use ready-made models and FMs, all without code.

```question
id: fnd-q-layer-choice
prompt: A product team wants to add a summarization feature using a large language model. It has no ML engineers, expects unpredictable traffic and wants to pay only for what it uses. Which option fits best?
choices:
  - text: Call a foundation model through Amazon Bedrock
    correct: true
  - text: Deploy an open-weight model from SageMaker JumpStart to a real-time endpoint
    why: That works, but the team would size, scale and pay for instances around the clock.
  - text: Train a summarization model with a SageMaker AI built-in algorithm
    why: Training a model is far more effort than calling one that already summarizes well.
  - text: Run the model on an EC2 GPU instance behind a load balancer
    why: This is the most operational work of all.
explanation: Bedrock is serverless and billed per token, which suits a team without ML operations experience and spiky traffic.
```

## Layer 4: Infrastructure

At the bottom you run frameworks yourself on Amazon EC2, Amazon EKS, Amazon ECS or AWS Batch,
usually with AWS Deep Learning AMIs or Deep Learning Containers. You manage scaling, patching,
scheduling and failures. Teams choose this for very specific control or to reuse an existing
Kubernetes platform. SageMaker HyperPod sits between layers 3 and 4: persistent, resilient
clusters for large-scale training and inference, managed with Slurm or Amazon EKS.

### Accelerators

| Family | Chip | Typical use |
|---|---|---|
| `g5`, `g6`, `g6e` | NVIDIA GPUs | Inference for mid-size models, fine-tuning, smaller training jobs |
| `p4d`, `p5` | NVIDIA high-end GPUs | Large-scale training and very large model inference |
| `trn1`, `trn2` | AWS Trainium | Cost-efficient deep learning training (AWS Neuron SDK) |
| `inf2` | AWS Inferentia2 | Cost-efficient high-throughput deep learning inference (AWS Neuron SDK) |
| `c7g`, `m7g` | AWS Graviton (Arm CPU) | Cost-efficient CPU inference and data processing |
| `c`, `m`, `r` | x86 CPUs | Classic ML (tree models, linear models), preprocessing, light inference |

On SageMaker AI the same families appear with an `ml.` prefix, such as `ml.g5.xlarge` or
`ml.inf2.xlarge`.

```card
id: fnd-c-trainium-inferentia
front: Which AWS-designed chips are for training and which for inference?
back: AWS Trainium (trn instances) for training; AWS Inferentia (inf instances) for inference. Both use the AWS Neuron SDK.
```

## Choosing a layer

```mermaid
flowchart TD
  Q1{Does an AI service<br/>do the task?} -- yes --> S1[Use the AI service]
  Q1 -- no --> Q2{Is it a generative task:<br/>text, chat, images, agents?}
  Q2 -- yes --> S2[Bedrock FM: prompt, then RAG,<br/>then customize if needed]
  Q2 -- no --> Q3{Custom model on<br/>your own data?}
  Q3 -- yes --> S3[SageMaker AI: built-in algorithm,<br/>script mode or your container]
  Q3 -- needs full infra control --> S4[EC2, EKS or HyperPod]
```

Go down a layer only for a reason you can name: accuracy on your data, a model the higher layer
does not offer, network or data control, or lower cost at high, steady volume.

```question
id: fnd-q-comprehend-custom
prompt: A company wants to route support emails into 12 categories specific to its business. It has 20,000 labeled emails and no data scientists. What is the lowest-effort solution?
choices:
  - text: Train an Amazon Comprehend custom classifier on the labeled emails
    correct: true
  - text: Write a PyTorch text classifier and train it with SageMaker AI script mode
    why: It works but needs ML skills the team does not have.
  - text: Use Amazon Comprehend's built-in sentiment analysis
    why: Sentiment is positive or negative, not the company's 12 categories.
  - text: Use Amazon Translate
explanation: Comprehend custom classification trains a model on your labels without any ML code, and serves it through the same Comprehend API.
```

```reflect
prompt: Why do exam answers that say "least operational overhead" so often point to a higher layer of the stack, and when would you still choose SageMaker AI or EC2?
answer: Higher layers move training, hosting, scaling and patching to AWS, so there is less to build and run. You drop to SageMaker AI when you need a model trained on your own data with your own algorithm or features, or control over instances, networking and deployment. You drop to EC2 or EKS when you need control even SageMaker AI does not give, or want to reuse an existing platform.
```
