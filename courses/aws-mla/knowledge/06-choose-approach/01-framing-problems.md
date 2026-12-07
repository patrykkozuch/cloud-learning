---
title: From business problem to ML task
minutes: 25
objectives:
  - Map a business question to an ML task type from the shape of its output and the labels you have
  - Tell apart multiclass and multi-label classification, regression, ranking, clustering, anomaly detection and forecasting
  - Weigh interpretability, accuracy, latency and cost when choosing a family of models
  - Decide between a custom model, a managed AI service and a foundation model
key_points:
  - "The output decides the task: a number is regression, one category is multiclass, several categories are multi-label, an ordered list is ranking, future values over time are forecasting"
  - "No labels means unsupervised: clustering for groups, anomaly detection for outliers, dimensionality reduction for compression"
  - "Interpretable models (linear models, small trees) are easier to explain to regulators; gradient-boosted trees usually win on tabular data; deep learning wins on images, audio and text"
  - "Foundation models generate and understand content without task-specific training, at a higher cost per prediction"
  - "Prefer the simplest option that meets the requirement: an AI service, then a foundation model or built-in algorithm, then custom code"
pretest: [ap-regression, ap-multilabel]
---

Task 2.1 of the exam guide is "choose appropriate modeling approaches". In practice that is a
chain of decisions: what kind of prediction is this, do we even need to train a model, and if
so, what family of model balances accuracy, interpretability, latency and cost.

## Read the task from the output

The most reliable way to classify a problem is to look at what the model must **return** and
whether you have **labels** (known correct answers) for past examples.

| The model returns | Task | Example |
|---|---|---|
| A number | Regression | Claim cost, delivery time, house price |
| One of two classes | Binary classification | Fraud or not, churn or not |
| One of several classes | Multiclass classification | Which of 12 departments handles a ticket |
| Any subset of several labels | Multi-label classification | All topics a ticket mentions |
| An ordered list | Ranking or recommendation | Products to show, search results |
| Future values of a series | Time-series forecasting | Next 8 weeks of demand per store |
| Groups (no labels) | Clustering | Customer segments |
| An outlier score (usually no labels) | Anomaly detection | Unusual sensor readings or logins |
| A smaller set of features | Dimensionality reduction | Compress 500 correlated features |
| New text, images, code or audio | Generative AI | Summaries, answers, product descriptions |

For images, the output also decides the task: one label for the whole image is
**classification**, a box per object is **object detection**, a class per pixel is
**semantic segmentation**, and a mask per individual object is **instance segmentation**.

```mermaid
flowchart TD
  Q[What must the model return?] --> L{Labeled examples?}
  L -- no --> U{Goal?}
  U -- groups --> C[Clustering]
  U -- outliers --> A[Anomaly detection]
  U -- fewer features --> D[Dimensionality reduction]
  L -- yes --> T{Output?}
  T -- number --> R[Regression]
  T -- category --> K[Classification:<br/>binary, multiclass, multi-label]
  T -- future values --> F[Forecasting]
  T -- ranked items --> P[Ranking / recommendation]
  Q --> G[New content?] --> FM[Foundation model]
```

:::exam
Watch the wording. "Exactly one of" points to multiclass; "all that apply" to multi-label;
"how much / how many" to regression; "no labeled data" to unsupervised methods; "by week for
the next quarter" to forecasting.
:::

```question
id: ap-q-fraud-labels
prompt: A payments company has millions of transactions, but only a few hundred have been confirmed as fraud, and new fraud patterns appear every month. Which approach is the most sensible starting point?
choices:
  - text: Combine anomaly detection (which needs no fraud labels) with a supervised classifier trained on the confirmed cases, and feed investigator decisions back as new labels
    correct: true
  - text: Clustering only, because there are too few labels for anything supervised
    why: The confirmed cases are valuable; ignoring them wastes signal.
  - text: Regression on the transaction amount
  - text: A foundation model asked "is this fraud?" for every transaction
    why: Costly at this volume and not grounded in the company's own fraud patterns.
explanation: Rare and evolving positives call for unsupervised detection of new patterns plus supervised learning from known cases, with a feedback loop that keeps adding labels.
```

## Model families and their trade-offs

| Family | Strengths | Weaknesses | Typical use |
|---|---|---|---|
| Linear and logistic regression | Fast, cheap, coefficients explain each prediction | Misses non-linear patterns unless you engineer features | Regulated decisions, baselines |
| Decision trees and rules | Easy to explain as rules | One tree overfits easily | Simple policies |
| Gradient-boosted trees (XGBoost, LightGBM, CatBoost) | Best accuracy on most tabular data, handle missing values | Harder to explain (use SHAP), many hyperparameters | Churn, fraud, pricing |
| Deep neural networks | Learn from images, audio, text and very large data | Need lots of data and GPUs, hard to explain | Vision, speech, custom NLP |
| Foundation models | General language and vision ability without task training | Cost and latency per request, non-deterministic, may hallucinate | Generation, extraction, assistants |

Four requirements decide between them:

- **Interpretability.** If every decision must be explained to a customer or regulator,
  favor inherently interpretable models, or at least add feature attributions such as SHAP
  values. Don't trade explainability for a negligible accuracy gain.
- **Performance.** Measure on your own validation data. A baseline (the majority class, a
  linear model, last year's value) shows whether a complex model is worth it.
- **Latency.** A fraud check inside a card authorization has milliseconds; a nightly
  marketing score has hours. Large models and ensembles cost latency.
- **Cost.** Training cost, inference cost per prediction at your volume, and the cost of the
  people who maintain it.

```card
id: ap-c-multiclass-multilabel
front: Multiclass or multi-label?
back: Multiclass assigns exactly one class per item (softmax over classes). Multi-label assigns any number of labels, one independent yes/no decision per label.
```

## Build, use a service, or call a foundation model?

```mermaid
flowchart LR
  S{Does a managed AI service<br/>already do the task?} -- yes --> AI[Use the AI service<br/>Textract, Comprehend, Rekognition...]
  S -- no --> G{Is the output generated<br/>content or language understanding?}
  G -- yes --> FM[Foundation model on Bedrock<br/>prompt, RAG, customize]
  G -- no --> B{Tabular, time series,<br/>or specialized data?}
  B --> SM[Train on SageMaker AI<br/>built-in algorithm or your code]
```

- **Managed AI services** solve common tasks (OCR, speech to text, translation, image labels)
  with an API call and no ML expertise. You trade control for speed.
- **Foundation models** handle open-ended language and vision tasks with prompts, and can be
  grounded with your data (RAG) or customized.
- **Custom models on SageMaker AI** remain the best answer for structured predictions on your
  own data (churn, fraud, demand), where a small model trained on your labels beats a general
  model in accuracy, latency and cost.

The approaches combine: an FM can extract fields from emails that then feed an XGBoost
model, and a classic classifier can route requests to the right FM prompt.

```question
id: ap-q-not-fm
prompt: A bank wants to predict, every night, which of its 3 million customers are likely to close their account next month, from 60 columns of account history. Which approach is the best fit?
choices:
  - text: Train a gradient-boosted tree model on SageMaker AI with the labeled history
    correct: true
  - text: Ask a foundation model to read each customer's history and answer yes or no
    why: Far more expensive and slower at this volume, and less accurate than a model trained on the bank's own labels.
  - text: Use Amazon Comprehend sentiment analysis
  - text: Use K-Means to cluster customers
    why: The bank has labels (past closures), so supervised learning uses them directly.
explanation: Structured, labeled, high-volume predictions are the home ground of classic supervised models.
```

```card
id: ap-c-interpretability
front: A regulator requires an explanation for each decision. What does this change?
back: Prefer an interpretable model (linear, small tree) if accuracy is close; otherwise add per-prediction feature attributions such as SHAP values and document the model.
```

```reflect
prompt: "For each request, name the task type and the first approach you'd try: (1) estimate the minutes until a delivery arrives; (2) tag photos with every visible product defect; (3) find unusual login patterns with no labeled attacks; (4) draft replies to customer emails."
answer: "(1) Regression, for example XGBoost on SageMaker AI with route and time features. (2) Multi-label image classification or object detection if defects must be located; Rekognition Custom Labels or a custom vision model. (3) Unsupervised anomaly detection, for example Random Cut Forest or IP Insights. (4) Generative AI: a foundation model on Bedrock with RAG over policies and past replies."
```
