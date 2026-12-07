---
title: How the exam works and how to approach it
minutes: 20
objectives:
  - Describe the MLA-C02 format, scoring and domain weights, including the beta period
  - Know what C02 added and removed compared with C01, and how to treat services whose availability changed
  - Find the deciding requirement in a scenario question and eliminate distractors
  - Plan the final weeks of preparation with this course's reviews, labs and practice exams
key_points:
  - "MLA-C02 has 65 questions at general availability (50 scored, 15 unscored), multiple choice or multiple response, scored 100-1,000 with 720 to pass; the beta has 85 questions in 170 minutes"
  - "Domains - data preparation 28%, model and FM development 24%, deployment and orchestration 24%, operating, monitoring and securing 24%; scoring is compensatory"
  - "C02 adds generative AI throughout (Bedrock, RAG, agents, evaluations, guardrails, token costs) and drops Neo edge optimization, BYOC, EFS or FSx training input and pruning"
  - "Every question has a deciding requirement - least operational overhead, lowest cost, latency, security or no ML expertise - that rules out answers which merely work"
  - "Answer every question (no penalty for guessing), flag hard ones and come back; on multiple response, every selected option must be correct"
pretest: [ex-async-choice, ex-invoke-least-privilege]
---

You have covered the content. This module is about turning knowledge into points: knowing the
exam's rules, reading questions the way they are written, and spotting the answer that meets
every requirement rather than one that merely works.

## The exam at a glance

| Item | MLA-C02 |
|---|---|
| Versions | C02 replaced the English C01 on 29 September 2026; Japanese, Korean and Simplified Chinese C01 stay until C02 reaches general availability |
| Beta period | 85 questions in 170 minutes, English only, USD 75; results within about five business days |
| Standard exam | 65 questions: 50 scored and 15 unscored, not marked as such |
| Question types | Multiple choice (one of four) and multiple response (two or more of five or more; all must be right) |
| Scoring | Scaled 100 to 1,000; 720 to pass; compensatory (no per-domain minimum); unanswered counts as wrong, guessing isn't penalized |
| Delivery | Pearson VUE test center or online proctoring; certification valid for three years |

Check the certification page shortly before booking: the time limit and price at general
availability were not yet announced when this course was written. The practice exam in this course
uses 65 questions in 130 minutes (the C01 standard) and a 72% pass mark.

## Domains

| Domain | Weight | Course modules |
|---|---|---|
| 1. Data Preparation for ML and AI | 28% | Ingesting and storing data, transforming and engineering features, data for generative AI, data quality and bias |
| 2. ML Model and Foundation Model Development | 24% | Foundations, choosing an approach, training and tuning, customizing foundation models, evaluation |
| 3. Deployment and Orchestration of ML and AI Workflows | 24% | Deployment, provisioning and scaling, MLOps |
| 4. Operating, Monitoring, and Securing ML and AI Solutions | 24% | Monitoring, cost and performance, security |

The practice exam samples questions in these proportions, and its results page shows your score
per domain.

## What changed from C01

**Added** across all domains: vector stores and embeddings, RAG document preparation and masking;
choosing and customizing Bedrock models, prompt engineering, NLP metrics, LLM-as-a-judge and human
evaluation; foundation model deployment options, Custom Model Import, agents, knowledge bases,
agent state, GPU scaling and Prompt Management; agent and foundation model monitoring, token costs,
CI/CD scanning, Bedrock API keys versus IAM credentials, and Bedrock Guardrails.

**Removed**: loading training data from EFS or FSx, pruning and compression to shrink models,
SageMaker Neo edge optimization, bring-your-own-container details, infrastructure monitoring with
EventBridge, and capacity troubleshooting such as provisioned concurrency and service quotas. The
course still mentions some of these as background; don't spend revision time on them.

## Services whose availability changed

The exam is written against a service list that changes more slowly than AWS does:

- **In maintenance since July 2026** (existing customers only): SageMaker Clarify, Model Monitor,
  Debugger, Ground Truth and Augmented AI, and Bedrock Agents (now "Agents Classic"). The exam
  guide still covers explainability, bias, monitoring and labeling, so learn how these work and
  what replaces them.
- **CodeGuru** is listed for code scanning although CodeGuru Security has ended; Amazon Inspector is
  the current answer, and CodeGuru is the answer when Inspector isn't offered.
- **Renamed**: SageMaker is now SageMaker AI, Kinesis Data Firehose is Amazon Data Firehose,
  Kinesis Data Analytics is Managed Service for Apache Flink, QuickSight is part of AWS Quick. The
  exam's Help button lists the short names it uses.
- **Out of scope** (distractors at most): AWS AppConfig, GuardDuty, Security Hub, AWS Signer,
  AWS RAM, Route 53, Cognito, WAF and Control Tower, among others.

## Reading scenario questions

Most questions describe a situation, state requirements and offer four plausible services. The
deciding requirement is usually one phrase:

| Phrase | Points toward |
|---|---|
| Least operational overhead, fully managed | Serverless and managed options; built-in features over custom code |
| Most cost-effective | The smallest option that meets the requirement: serverless, async, batch, Spot training, smaller models |
| Real time, milliseconds | Real-time endpoints, online feature store, in-memory stores |
| Near real time, within minutes | Firehose buffering, micro-batches, event-driven jobs |
| No ML expertise | AI services and Bedrock before custom training |
| Without changing application code | Configuration features (traffic shifting, auto scaling, guardrails) |
| Least privilege | The narrowest action on the narrowest resource, with conditions |
| Regulated or sensitive data | KMS, private networking, isolation, PII handling, audit trails |
| Explain individual predictions | SHAP-based attributions |

A useful routine:

1. Read the last sentence first: what exactly is being asked?
2. Underline the hard requirements (latency, data size, cost, security, effort).
3. Remove answers that violate any hard requirement, then those that add needless work.
4. Between two survivors, pick the one that uses a managed feature built for the purpose.

```question
id: ex-q-overhead-keyword
domain: deploy
prompt: A team must deploy a small scikit-learn model for an internal tool used a few times an hour. Occasional cold starts are acceptable, and the team wants the least operational overhead and lowest cost. Which option should it choose?
choices:
  - text: SageMaker AI serverless inference
    correct: true
  - text: An Auto Scaling group of EC2 instances running a Flask server
    why: It works, but the team manages servers and pays for idle instances.
  - text: An EKS cluster with the model in a pod
    why: Far more to operate than the use case needs.
  - text: A real-time endpoint on a GPU instance
    why: A GPU instance billed around the clock is the opposite of lowest cost.
explanation: Low, intermittent traffic with tolerance for cold starts is the classic case for serverless inference, which bills per request.
```

## Time and tactics

- About two minutes per question. If a question takes more than three, choose your best answer,
  flag it and move on.
- Answer every question; there is no penalty for wrong answers.
- On "Which TWO" or "Which THREE" questions, choose exactly that many; each choice must be
  correct on its own. There is no partial credit.
- Unscored questions look like the others, so treat every question as if it counts.
- Distractors are usually real services used for the wrong job (Macie for data quality, Inspector
  for PII), retired options, or answers that work with far more effort.

```question
id: ex-q-partial-credit
type: truefalse
exam: false
prompt: On a multiple-response question with two correct answers, choosing one correct and one wrong answer earns half a point.
answer: false
explanation: Multiple-response questions earn credit only when all selected answers are correct and complete.
```

## The last two weeks

- Do your daily reviews; the spaced-repetition queue focuses on what you are about to forget.
- Take a practice exam, then study the explanations of every miss and the weakest domain on the
  results page. Repeat with a new practice exam a few days later.
- Redo the labs you found hardest without looking at the solution.
- Aim for a steady 80% or more on practice exams before you sit the real one.

```card
id: ex-c-exam-format
front: What are the key facts about the MLA-C02 exam?
back: 65 questions at general availability (50 scored, 15 unscored; the beta has 85 in 170 minutes), multiple choice and multiple response, scaled score 100-1,000 with 720 to pass, compensatory scoring, no penalty for guessing. Domains - data 28%, development 24%, deployment 24%, operations and security 24%.
```

```card
id: ex-c-deciding-requirement
front: How do you pick between several answers that would all work?
back: Find the deciding requirement - least operational overhead, lowest cost, latency, least privilege, no ML expertise or no code changes - remove answers that break a hard requirement, then those that add work, and prefer the managed feature built for the job.
```

```reflect
prompt: "Look at your last practice exam results by domain. Which domain is weakest, which three topics caused most of the misses there, and what will you do about each before the exam?"
answer: "A good plan names specific topics (for example inference options, drift statistics or guardrail policies), returns to the matching lessons and flashcards, redoes a related lab, and schedules a second practice exam to check the improvement."
```
