---
title: Labeling and human review
minutes: 25
objectives:
  - Design a SageMaker Ground Truth labeling job with the right task type, workforce and number of workers per item
  - Reduce labeling cost with automated data labeling and improve quality with annotation consolidation and verification jobs
  - Choose between Ground Truth workforces, Amazon A2I and other labeling options, and know their availability
  - Collect demonstrations, preference rankings and human evaluations for foundation models
key_points:
  - "Ground Truth workforces: Amazon Mechanical Turk (public crowd, never for confidential data), private (your own people via Amazon Cognito or OIDC) and vendor (AWS Marketplace)"
  - "Automated data labeling uses active learning: people label a sample, a model labels the items it is confident about, and uncertain items go back to people"
  - "Each item can go to several workers; annotation consolidation merges their answers into one more reliable label"
  - "Ground Truth, A2I and the Mechanical Turk workforce stopped accepting new customers on 30 July 2026 (existing users keep access) and Ground Truth Plus ended on 30 June 2026; the exam still tests the concepts"
  - "Amazon A2I adds human review of individual predictions in production, triggered by conditions such as low confidence; it has built-in Textract and Rekognition integrations"
pretest: [dq-ground-truth-private, dq-a2i]
---

A supervised model can only be as good as its labels. Noisy, inconsistent or biased labels set
a ceiling that no algorithm can break through, so labeling is a design problem: clear
instructions, the right people, redundancy and quality checks.

:::warning Availability in 2026
SageMaker Ground Truth, Amazon Augmented AI (A2I) and the Mechanical Turk workforce stopped
accepting **new customers** on 30 July 2026. Accounts that already used them keep full access,
without new features. Ground Truth Plus, the managed labeling service, ended on 30 June 2026.
The MLA-C02 exam guide still lists labeling skills, so learn the concepts below; they apply to
any labeling tool. New projects can use a labeling vendor, an open-source labeling tool on AWS,
or a review workflow of their own (for example AWS Step Functions with a review queue).
:::

## SageMaker Ground Truth

A Ground Truth **labeling job** reads an input manifest (one JSON line per item, pointing to
the object in S3), sends tasks to workers through a worker UI, and writes an **output manifest**
with the labels and metadata such as confidence and the worker answers.

| Built-in task type | Example |
|---|---|
| Image classification (single or multi-label) | Is this X-ray normal? Which defects are visible? |
| Bounding box | Draw a box around each forklift |
| Semantic segmentation | Paint every pixel that is road |
| Text classification (single or multi-label) | Is this review positive, negative or neutral? |
| Named entity recognition | Mark product names and prices in an email |
| Video frame object detection and tracking | Track each car across frames |
| 3D point cloud | Label objects in lidar scans |
| Label verification and adjustment | Check or correct labels from an earlier job |

When none fits, a **custom template** (HTML with Crowd elements) defines the UI, with an
optional **pre-annotation Lambda** that prepares each task and a **post-annotation Lambda** that
consolidates the answers.

### Choosing the workforce

| Workforce | Who | Use when |
|---|---|---|
| Amazon Mechanical Turk | A public, on-demand crowd | Data is public or non-sensitive, tasks need no expertise, and you want scale and speed |
| Private | Your employees or contractors, signed in through Amazon Cognito or your OIDC identity provider | Data is confidential or regulated, or labels need domain experts |
| Vendor | Labeling companies listed in AWS Marketplace | You need a managed external team that has been reviewed for security |

:::exam
Confidential, personal or regulated data never goes to the public Mechanical Turk crowd. When
a scenario mentions medical, legal or internal data, or expert labelers, the answer is a
**private** (or a vetted vendor) workforce.
:::

### Quality and cost controls

- **Workers per item** and **annotation consolidation.** Sending each item to several workers
  and merging their answers (a confidence-weighted vote for classes, overlapping boxes merged for
  detection) produces better labels than any single worker. More workers cost more, so use
  more for hard or critical tasks.
- **Clear instructions** with good and bad examples. Most label noise comes from ambiguous
  instructions, not careless workers.
- **Verification and adjustment jobs** chain after a labeling job: a second, often more expert
  team checks or fixes the labels.
- **Automated data labeling** (active learning) for large jobs of supported types such as image
  and text classification, bounding boxes and semantic segmentation:

```mermaid
flowchart LR
  S[Random sample] --> H[Human labels]
  H --> M[Train labeling model]
  M --> C{Confident?}
  C -- yes --> A[Auto label]
  C -- no --> H
```

Automated labeling only pays off on large datasets (thousands of items or more), and you
still pay for the human labels and the training it needs.

```question
id: dq-q-label-noise
prompt: Two workers often disagree on whether short support tickets are "billing" or "account" issues. Which TWO changes improve label quality most directly?
type: multi
choices:
  - text: Rewrite the instructions with clear definitions and examples of borderline tickets
    correct: true
  - text: Send each ticket to more workers and consolidate the answers
    correct: true
  - text: Switch on automated data labeling
    why: Active learning saves cost; it learns from the same noisy human labels.
  - text: Use fewer workers per ticket to reduce cost
  - text: Increase the task time limit
explanation: Ambiguity is fixed at the source with better instructions, and redundancy with consolidation averages out individual mistakes.
```

## Buying labels instead of running labeling

Not every team wants to run a labeling operation. The options:

- A **vendor workforce** inside Ground Truth: you keep the job design, a vetted company does the
  work.
- A **labeling company directly**: you hand over data and guidelines and receive labels, with
  the vendor's own quality process. (AWS's own managed offering, Ground Truth Plus, ended in
  June 2026.)
- **Mechanical Turk** on its own for simple crowd tasks (surveys, categorization of public
  data). For ML datasets, Ground Truth adds the manifests, templates, consolidation and active
  learning.

Whichever you choose, keep a **gold set**: items with known correct labels, mixed into the work
to measure each labeler's accuracy.

## Amazon Augmented AI (A2I)

Ground Truth labels **datasets** before training. **A2I** puts people into the loop for
**individual predictions** after deployment.

```mermaid
flowchart LR
  R[Request] --> P[Model prediction]
  P --> C{Activation condition met?<br/>e.g. low confidence}
  C -- no --> D[Use prediction]
  C -- yes --> H[Human loop:<br/>review task]
  H --> O[Reviewed result in S3]
  O --> D
```

- A **flow definition** sets the workforce, the review template and the **activation
  conditions** (for example confidence below a threshold, or a random sample for auditing).
- **Built-in integrations**: Amazon Textract (key-value extraction from documents) and Amazon
  Rekognition (content moderation). A **custom** task type works with any model, including a
  SageMaker endpoint or an LLM: your code calls `StartHumanLoop` when the condition is met.
- Reviewed results land in S3 and are excellent **new training data** for the next model
  version.

```question
id: dq-q-a2i-audit
prompt: A content moderation model is accurate, but compliance wants humans to audit a random 2% of all predictions, plus every prediction with confidence below 70%. Which approach fits?
choices:
  - text: An Amazon A2I flow definition with activation conditions for low confidence, plus a random sample of predictions sent to human loops
    correct: true
  - text: A daily Ground Truth labeling job over all predictions
    why: That labels everything in batches and is far more expensive than a sample.
  - text: SageMaker Model Monitor
    why: Model Monitor detects drift statistically; it does not route items to people.
  - text: Raise the threshold so the model never returns low-confidence answers
explanation: A2I is built for conditional and sampled human review of production predictions, and the reviewed items become labeled data.
```

## Human data for foundation models

Foundation model customization and evaluation need human data too:

| Need | What people produce | Used for |
|---|---|---|
| Demonstrations | The ideal response for a prompt | Supervised fine-tuning |
| Preferences | A ranking or a choice between two responses | Preference tuning (RLHF, DPO) and reward models |
| Human evaluation | Ratings of helpfulness, accuracy, tone or safety | Comparing models and prompts |

Ground Truth custom templates (or any labeling tool) collect demonstrations and rankings;
Amazon Bedrock model evaluation supports **human-based evaluation jobs** with your own work
team, covered in the evaluation module.

```card
id: dq-c-gt-vs-a2i
front: Ground Truth or A2I?
back: Ground Truth labels datasets in batches, usually before training. A2I sends individual production predictions to people when a condition (low confidence, random audit) is met.
```

```card
id: dq-c-workforces
front: What are the three Ground Truth workforce types?
back: Mechanical Turk (public crowd, non-sensitive data), private (your own people via Cognito or OIDC) and vendor (vetted companies from AWS Marketplace).
```

:::note
The course emulator has no Ground Truth or A2I, so this lesson has no lab. The ideas you need
for the exam are the choices above: task type, workforce, workers per item, automated labeling
and when to put a person into the loop.
:::

```reflect
prompt: You must label 300,000 product photos into 40 categories, and 5% of them show customers' faces. Sketch the labeling setup.
answer: "Remove or blur the photos with faces first (or route them to a private team), because they contain personal data. For the rest, a Ground Truth image classification job with clear category definitions and examples, three workers per image with consolidation, and automated data labeling to cut cost at this volume. Mechanical Turk or a vendor is fine for non-sensitive photos; add a verification job on a sample of the output to measure label accuracy."
```
