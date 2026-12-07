---
title: The Well-Architected Framework and the exam
minutes: 20
objectives:
  - Name the six Well-Architected pillars and map them to the exam domains
  - Apply the general design principles to an architecture choice
  - Read a scenario for its requirements, constraints and qualifier
  - Eliminate distractors systematically and manage time on a 65-question exam
key_points:
  - "Six pillars: operational excellence, security, reliability, performance efficiency, cost optimisation and sustainability"
  - The exam domains mirror four pillars — secure (30%), resilient (26%), high-performing (24%) and cost-optimised (20%)
  - An answer must meet every stated requirement first; only then does the qualifier (MOST cost-effective, LEAST operational overhead) choose between the survivors
  - "\"Least operational overhead\" favours managed and serverless services; \"minimal changes to the application\" favours drop-in replacements"
  - SAA-C03 has 65 questions (50 scored, 15 unscored) in 130 minutes, scored 100–1,000 with 720 to pass, and no penalty for guessing
pretest: [fnd-least-ops, fnd-pillar-reliability]
---

The exam is not a quiz on service limits. Each question describes a business problem and asks
you to choose the architecture that best meets its requirements — exactly what the AWS
**Well-Architected Framework** teaches. Learn the framework's vocabulary and the questions start
to look familiar.

## The six pillars

| Pillar | The question it asks | Exam domain |
|---|---|---|
| **Operational excellence** | Can we run, observe and improve this system safely? | Spread across all domains (automation, monitoring) |
| **Security** | Are identities, data and networks protected, and can we detect problems? | Design secure architectures (30%) |
| **Reliability** | Does the workload recover from failures and meet demand? | Design resilient architectures (26%) |
| **Performance efficiency** | Are we using the right resource types and sizes as demand changes? | Design high-performing architectures (24%) |
| **Cost optimisation** | Are we paying only for what delivers value? | Design cost-optimized architectures (20%) |
| **Sustainability** | Are we minimising the environmental impact of the workload? | Rarely tested directly; it rewards the same choices as cost (right-sizing, managed services, Graviton) |

The **AWS Well-Architected Tool** in the console walks a team through the pillar questions for a
workload, records risks and tracks improvements. **Lenses** add questions for specific workloads
(serverless, SaaS, machine learning, and more).

## General design principles

These come up again and again, often as the reason one answer beats another:

- **Stop guessing capacity.** Scale with demand (Auto Scaling, serverless) instead of buying for
  the peak.
- **Test at production scale.** Create a full-size test environment on demand and delete it after.
- **Automate.** Infrastructure as code and automated recovery remove error-prone manual steps.
- **Design for failure.** Assume any component can fail; remove single points of failure.
- **Loosely couple.** Components that talk through queues and events fail and scale independently.
- **Use managed services.** Let AWS run what does not differentiate you.
- **Drive architectures with data.** Measure, then decide.

```card
id: c-fnd-pillars
front: List the six Well-Architected pillars.
back: Operational excellence, security, reliability, performance efficiency, cost optimisation, sustainability.
```

## Anatomy of an exam question

Almost every question has three parts:

```mermaid
flowchart LR
  s["Scenario<br/>what exists today"] --> r["Requirements and constraints<br/>must be HA, must stay private,<br/>no code changes, budget..."]
  r --> q["Qualifier<br/>MOST cost-effective?<br/>LEAST operational overhead?<br/>MOST secure?"]
```

Work through it in that order:

1. **Underline the requirements.** *Highly available*, *encrypted at rest*, *within milliseconds*,
   *without changing the application*, *for seven years*. Each one eliminates options.
2. **Find the qualifier.** It decides between answers that all *work*.
3. **Only then read the options**, and strike out every one that misses a requirement.

| Qualifier | What usually wins |
|---|---|
| **LEAST operational overhead** | Managed or serverless services; built-in features over custom scripts |
| **MOST cost-effective** | The cheapest option that still meets every requirement — not the cheapest option overall |
| **MOST secure** | Least privilege, private connectivity, encryption with managed keys, no long-term credentials |
| **Minimal changes to the application** | Drop-in replacements: same engine on RDS, NFS on EFS, the same protocol on Amazon MQ |
| **Highest availability / fault tolerant** | Multiple AZs at every tier; multiple Regions when the scenario says so |

:::exam Exam tip
"MOST cost-effective" never means "cheapest at any cost". An answer that saves money but drops a
requirement — the data must survive an AZ failure, the job must finish in an hour — is wrong.
:::

```question
id: fnd-qualifier
prompt: >-
  A company needs to run a nightly 20-minute script that resizes images in an S3 bucket. The
  requirement is the LEAST operational overhead. Which option fits best?
choices:
  - text: An AWS Lambda function started by an Amazon EventBridge schedule
    correct: true
  - text: A cron job on an always-on EC2 instance
    why: Works, but you patch, monitor and pay for an instance that is idle 23 hours a day.
  - text: A self-managed Kubernetes cluster that runs a CronJob
    why: Far more to operate than the job needs.
  - text: A developer runs the script from a laptop every night
    why: Manual, unreliable and not an architecture.
explanation: A scheduled, short, stateless job is the textbook case for serverless. Lambda runs up to 15 minutes per invocation, and the work splits naturally across images.
```

## Eliminating distractors

Wrong options usually fail in one of a few predictable ways:

- **Misses a requirement** — a single-AZ design when the scenario says highly available.
- **Wrong kind of service** — a file system where object storage is needed, a cache where a
  database is needed.
- **Insecure practice** — access keys in code or user data, public buckets, the root user,
  opening a port to `0.0.0.0/0`.
- **Needless operations** — a self-managed cluster on EC2 when a managed service does the job.
- **Doesn't exist** — a feature or service behaviour that sounds plausible but is invented.

For **multiple-response** questions the prompt says how many to pick (*Choose TWO*). Each correct
option usually covers a different requirement, so match options to requirements one by one.

## The exam itself

| | SAA-C03 |
|---|---|
| Questions | 65: 50 scored and 15 unscored (you cannot tell which) |
| Time | 130 minutes — about two minutes per question |
| Question types | Multiple choice (one of four) and multiple response (two or more of five or more) |
| Scoring | Scaled from 100 to 1,000; **720** passes. Compensatory: you pass on the total, not per domain |
| Guessing | No penalty. Never leave a question blank |
| Delivery | Pearson VUE test centre or online proctoring |

Flag long or uncertain questions, move on, and come back with the time you saved. If English is
not your first language you can request a 30-minute extension before you book.

## How this course works

Each lesson starts with a short warm-up — getting it wrong is expected and helps you learn — and
ends with a free-recall step. The questions and flashcards you meet go into spaced review. Labs
build the architectures from the lessons against a local AWS emulator, so you can experiment
without an AWS bill. The practice exam draws 65 questions in proportion to the domain weights;
take it once early as a baseline, then again in the final week.

```reflect
prompt: In your own words, why should you read the requirements and the qualifier before reading the answer options?
answer: The options are written to be plausible. If I read them first I anchor on familiar service names; if I read the requirements first I can strike out every option that misses one, and use the qualifier only to choose between options that all work.
```
