---
title: The ML lifecycle and the ML engineer's job
minutes: 20
objectives:
  - Describe the phases of the ML lifecycle and the loop that connects them
  - Turn a business goal into an ML problem with a success metric and a baseline
  - Recognise when a problem does not need machine learning
  - Explain how the lifecycle changes when you build on a foundation model, and why MLOps exists
key_points:
  - "The lifecycle is a loop: frame the problem, prepare data, develop the model, deploy, monitor, and feed what you learn back into data and retraining"
  - Agree a business-aligned success metric and a baseline before training anything; accuracy is misleading when one class is rare
  - Use ML when the rule is too complex to write down but can be learned from examples; when an exact rule exists, write code
  - "With foundation models the effort moves from training to model selection, prompts, retrieval, customization and evaluation"
  - "MLOps versions code, data and models, automates training and deployment, and monitors models so they can be retrained"
pretest: [fnd-lifecycle-order, fnd-business-metric]
---

A machine learning engineer turns a working model idea into a system that runs reliably in
production: data flows in, models are trained and tested automatically, predictions are served
at the right cost and latency, and someone notices when quality drops. The AWS Certified
Machine Learning Engineer – Associate exam (MLA-C02) tests exactly that work, for classic ML
models and for applications built on foundation models (FMs).

## The lifecycle is a loop

Every ML system, whatever the algorithm, goes through the same phases:

```mermaid
flowchart LR
  A[Frame the<br/>business problem] --> B[Collect and<br/>prepare data]
  B --> C[Develop the model:<br/>train, tune, evaluate]
  C --> D[Deploy]
  D --> E[Monitor in<br/>production]
  E -- drift, new data,<br/>new requirements --> B
  E -- metric no longer<br/>fits the goal --> A
```

| Phase | Questions you answer | Exam domain |
|---|---|---|
| Frame the problem | What decision will the model support? How will we measure success? Is ML needed at all? | 2 |
| Prepare data | Where does the data live? Is it clean, labeled, representative and unbiased? Which features help? | 1 |
| Develop the model | Which approach and algorithm? How do we train, tune and evaluate it? | 2 |
| Deploy | Real-time, serverless, asynchronous or batch? Which instances? How do we roll out safely? | 3 |
| Monitor and maintain | Is the input data drifting? Is quality, latency or cost slipping? Is it secure? | 4 |

The arrows back are the point. A model is trained on a snapshot of the past; the world moves on.
Customer behavior changes, a new product launches, a sensor is replaced. Monitoring tells you
when the model no longer matches reality, and the pipeline you built lets you retrain and
redeploy without heroics.

## Framing: from business goal to ML problem

"Reduce churn" is a goal, not an ML problem. Framing makes it one:

1. **The decision.** Which customers should the retention team call this week?
2. **The prediction.** The probability that each customer cancels in the next 30 days:
   *binary classification*.
3. **The label.** Did the customer cancel within 30 days of the snapshot date? You need history
   with that answer.
4. **The success metric.** Agreed with the business, before you train. For churn, perhaps
   "of the 500 customers we call, how many would really have left" (precision at 500).
5. **The baseline.** What happens today without a model: a simple rule ("customers whose usage
   fell by half") or the trivial model that always predicts the majority class. A model is only
   worth deploying if it beats the baseline by enough to pay for itself.

:::warning Accuracy hides failure on rare events
When fraud is 0.2% of transactions, a "model" that answers *not fraud* every time is 99.8%
accurate and catches nothing. For imbalanced problems, agree on precision, recall, F1, the
area under the precision-recall curve, or a cost-weighted metric. The evaluation module covers
these in depth.
:::

```question
id: fnd-q-framing-label
prompt: You frame "reduce churn" as binary classification on monthly customer snapshots. What is the label for each snapshot?
choices:
  - text: Whether that customer cancelled within the agreed window after the snapshot date, for example 30 days
    correct: true
  - text: The customer's total spend to date
    why: That is a feature, not the outcome you want to predict.
  - text: Whether the retention team called the customer
    why: That is an action the model is meant to guide, not the outcome.
  - text: The customer's predicted churn probability
    why: That is the model's output. The label is the ground truth it learns from.
explanation: The label is the known outcome in historical data. Defining it precisely, including the time window, prevents a model that quietly learns the wrong thing.
```

### When not to use ML

Machine learning learns a rule from examples. It earns its cost when the rule is too complex to
write by hand: recognising damage in photos, ranking products for a user, spotting unusual
transactions. It is the wrong tool when:

- **An exact rule exists.** Tax rates, eligibility rules, unit conversions: write code.
- **There is no data, or no label.** A model cannot learn an outcome nobody recorded.
- **Every decision must be fully explained by fixed rules,** and an interpretable model would
  still not satisfy the requirement.
- **Mistakes are unacceptable and cannot be caught by a human review step.**

:::exam Reading the question
Exam scenarios often hint at the answer with phrases such as *least operational overhead*,
*minimal code changes*, *most cost-effective* or *lowest latency*. Underline them: several
answers may work, and the phrase decides which one is best.
:::

## Classic ML and foundation models

The lifecycle is the same for an application built on a foundation model, but the work inside
each phase changes:

| Phase | Classic custom model | Application on a foundation model |
|---|---|---|
| Prepare data | Labeled examples, features, train/validation/test splits | Documents for retrieval (chunked and embedded), prompt-response pairs for fine-tuning, evaluation sets |
| Develop | Choose an algorithm, train, tune hyperparameters | Choose an FM, engineer prompts, add retrieval (RAG), customize only if needed |
| Evaluate | Precision, recall, RMSE and friends on a held-out test set | The same where there are labels, plus text metrics, LLM-as-a-judge and human review |
| Deploy | Model artifact on an endpoint or a batch job | Mostly an API call to Amazon Bedrock; your own hosting for open-weight or custom models |
| Monitor | Data drift, prediction quality, latency, cost | Also token usage, hallucinations, guardrail interventions, agent tool failures |

Training a large model from scratch is rarely the answer for an associate-level engineer. You
start from a pre-trained FM and climb the customization ladder only as far as you need:
**prompt engineering → retrieval-augmented generation → fine-tuning**. The modules on model
development return to this ladder.

```question
id: fnd-q-genai-first-step
prompt: A team wants a chatbot that answers questions about its internal HR policies, which change every quarter. Which approach should it try first?
choices:
  - text: An existing foundation model, with retrieval of the current policy documents added to each prompt (RAG)
    correct: true
  - text: Train a new language model from scratch on the policy documents
    why: Training from scratch needs enormous data and compute, and would have to be repeated every quarter.
  - text: Fine-tune a model every quarter so that it memorizes the policies
    why: Fine-tuning teaches style and tasks well but is a poor way to keep facts current; RAG picks up new documents as soon as they are indexed.
  - text: Write a rules engine with one rule per policy question
explanation: RAG keeps answers grounded in the current documents and lets the model cite them. Fine-tuning is for changing behavior, not for injecting fast-changing knowledge.
```

## MLOps: engineering the loop

In ordinary software, the code defines the behavior. In ML, behavior comes from **code plus
data**: change either and you get a different model. MLOps applies DevOps practices to that
reality:

- **Version everything.** Code in Git; datasets and features by version or snapshot; models in a
  registry with their metrics, lineage and approval status.
- **Automate the pipeline.** Data validation, training, evaluation and registration run as a
  pipeline, not as a notebook someone remembers to rerun.
- **Gate deployments.** A new model is promoted only if it beats the current one on the agreed
  metrics, passes bias and quality checks, and is approved.
- **Deploy safely.** Shadow tests, canary or linear traffic shifting, and automatic rollback on
  alarms.
- **Monitor and retrain.** Data quality, drift, prediction quality, latency and cost, with
  triggers that start the pipeline again.

Teams usually mature in steps: manual notebooks, then an automated training pipeline, then CI/CD
that tests and deploys the pipeline itself. The exam expects you to recognise each step and the
AWS services that implement it: SageMaker Pipelines and the Model Registry, Step Functions,
Amazon MWAA, CodePipeline, EventBridge and SageMaker Model Monitor all appear later in the
course.

```card
id: fnd-c-lifecycle
front: What are the phases of the ML lifecycle?
back: Frame the business problem, collect and prepare data, develop the model (train, tune, evaluate), deploy, and monitor, with monitoring feeding back into data preparation and retraining.
```

```card
id: fnd-c-baseline
front: What is a baseline in an ML project?
back: The performance you get without the new model, such as today's rule or a trivial model that predicts the majority class. A model must beat it by enough to justify its cost.
```

## What the exam expects of you

The exam guide describes the target candidate as someone with at least a year of hands-on
experience with SageMaker AI, Amazon Bedrock and related services, coming from a role such as
backend developer, DevOps engineer, data engineer or data scientist. It explicitly leaves out
designing complete end-to-end ML architectures and setting ML strategy. Expect questions about
*how* to build, deploy, automate, monitor, scale and secure, not about which business to start.

| Domain | Weight |
|---|---|
| 1. Data preparation for ML and AI | 28% |
| 2. ML model and foundation model development | 24% |
| 3. Deployment and orchestration of ML and AI workflows | 24% |
| 4. Operating, monitoring and securing ML and AI solutions | 24% |

```reflect
prompt: "Pick an ML use case you know, such as a recommendation, a forecast or a document classifier. Frame it as an ML problem: the decision it supports, the prediction, the label, the success metric and the baseline."
answer: "A good framing names a concrete decision (which customers to call), the prediction type (probability of churn in 30 days, a binary classification), a label that exists in historical data (cancelled within 30 days of the snapshot), a business-aligned metric agreed in advance (precision among the 500 customers called), and a baseline to beat (today's usage-drop rule, or always predicting the majority class)."
```
