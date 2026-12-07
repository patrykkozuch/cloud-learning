---
title: Measuring bias in data
minutes: 30
objectives:
  - Recognize the common sources of bias in training data
  - Compute and interpret SageMaker Clarify pre-training metrics such as CI, DPL, KS and CDD
  - Configure a Clarify bias analysis and know where it runs in a workflow
  - Find bias in text and image datasets and choose mitigations
key_points:
  - "Bias enters through sampling, historical labels, measurement, proxies and labelers, long before training"
  - "CI = (n_a − n_d) / (n_a + n_d) measures how under-represented facet d is; DPL = q_a − q_d compares positive label rates"
  - "KL, JS, Lp, TVD and KS compare the label distributions of two facets; CDD conditions on a group variable to expose Simpson's paradox"
  - "Clarify runs as a SageMaker processing job (also from Data Wrangler and as a Pipelines check step) and writes analysis.json plus a report to S3; since July 2026 new accounts compute the same formulas in their own code"
  - "Dropping the sensitive attribute is not enough: proxies such as postal code carry the same signal, so keep the attribute for measurement"
pretest: [dq-class-imbalance-ci, dq-dpl]
labs: [bias-imbalance]
---

"Bias" in ML has two meanings. Statistical bias is a model that is systematically wrong
(underfitting). This lesson is about the other kind: data that treats **groups of people**
differently, so that a model trained on it repeats or amplifies the difference.

## Where bias comes from

| Source | What happens | Example |
|---|---|---|
| Sampling (selection) | Some groups are under-represented in the data | A voice dataset recorded mostly by young speakers |
| Historical (label) | Labels reflect past unfair decisions | Past loan approvals that favored one neighborhood |
| Measurement | Features are measured worse for some groups | A sensor that is less accurate on darker skin |
| Proxy | A neutral-looking feature encodes a sensitive one | Postal code standing in for ethnicity |
| Labeler | Annotators bring their own assumptions | Dialect speech labeled "unprofessional" |
| Aggregation | One model for groups that behave differently | A medical threshold tuned on one population |

## Facets and the Clarify vocabulary

SageMaker Clarify compares two groups:

- **Facet d** is the group you select as sensitive (for example `gender = female`, or
  `age < 25`).
- **Facet a** is everyone else.
- The **label value of interest** is the positive outcome (approved, hired, `1`), set with
  `label_values_or_threshold`.

With `n` for counts and `q` for the share of a facet that has the positive label:

| Metric | Formula / meaning | Range | Read it as |
|---|---|---|---|
| Class imbalance (CI) | (n_a − n_d) / (n_a + n_d) | −1 to 1 | Near ±1: one facet barely appears in the data |
| Difference in proportions of labels (DPL) | q_a − q_d | −1 to 1 | Positive: facet a gets the positive label more often |
| Kullback-Leibler (KL) | Divergence of facet a's label distribution from facet d's | 0 to ∞ | Not symmetric |
| Jensen-Shannon (JS) | Symmetric, bounded version of KL | 0 to ln 2 | 0 means identical distributions |
| Lp-norm (LP) | Distance between the label distributions (default p = 2) | 0 and up | |
| Total variation distance (TVD) | Half the L1 distance between label distributions | 0 to 1 | |
| Kolmogorov-Smirnov (KS) | Largest difference for any label value | 0 to 1 | |
| Conditional demographic disparity (CDD, method `CDDL`) | Disparity in outcomes within each subgroup of a **group variable**, averaged | −1 to 1 | Positive: facet d gets more of the rejections than of the acceptances |

Worked example: 9,000 applicants in facet a and 1,000 in facet d give
CI = (9,000 − 1,000) / 10,000 = **0.8**. If 60% of facet a and 30% of facet d were approved,
DPL = 0.6 − 0.3 = **0.3**.

:::exam
Know CI and DPL well enough to compute them from counts in your head, and know that CDD is the
metric that accounts for a confounding group variable (Simpson's paradox). The other
distribution metrics (KL, JS, LP, TVD, KS) all answer "how different are the label
distributions of the two facets?".
:::

```question
id: dq-q-cdd
prompt: Overall, applicants from facet d are rejected more often. But they mostly apply to the most competitive departments, and within each department their acceptance rate matches facet a. Which Clarify metric takes the department into account?
choices:
  - text: Conditional demographic disparity (CDD), with department as the group variable
    correct: true
  - text: Class imbalance (CI)
    why: CI only counts how many members each facet has.
  - text: Difference in proportions of labels (DPL)
    why: DPL compares overall label rates and would show the disparity without the department context.
  - text: Kolmogorov-Smirnov (KS)
explanation: CDD computes the disparity inside each subgroup and averages it, so it separates real disparity from differences caused by a confounding variable.
```

## Running a Clarify bias analysis

:::warning Availability in 2026
SageMaker Clarify stopped accepting new customers on 30 July 2026; accounts that already used it
keep full access. The exam guide still names Clarify, so learn how it works. For new projects,
AWS recommends computing the same published metrics (CI, DPL and the rest) with pandas or
scikit-learn, the open-source **SHAP** library for explanations, and **fmeval** or Amazon
Bedrock Evaluations for foundation models. The formulas are the same either way.
:::

Clarify runs as a **SageMaker processing job** with an analysis configuration. The SageMaker
Python SDK builds the file for you; underneath it looks like this:

```json
{
  "dataset_type": "text/csv",
  "headers": ["age", "income", "gender", "department", "approved"],
  "label": "approved",
  "label_values_or_threshold": [1],
  "facet": [{"name_or_index": "gender", "value_or_threshold": ["female"]}],
  "group_variable": "department",
  "methods": {
    "pre_training_bias": {"methods": ["CI", "DPL", "KL", "JS", "LP", "TVD", "KS", "CDDL"]},
    "report": {"name": "report", "title": "Loan applications: pre-training bias"}
  }
}
```

The job writes `analysis.json` and a human-readable report to S3. You can also run it:

- from **SageMaker Data Wrangler** (the bias report analysis) while exploring data,
- in **SageMaker Pipelines** as a `ClarifyCheckStep` that compares results with a baseline and
  can stop the pipeline,
- after training, for **post-training** metrics on predictions (such as disparate impact and
  per-group recall), and in production with Model Monitor bias drift monitoring. Those are
  covered in the evaluation and monitoring modules.

```mermaid
flowchart LR
  D[(Dataset in S3)] --> J[Clarify processing job]
  C[analysis config:<br/>label, facet, group] --> J
  J --> A[analysis.json]
  J --> R[Report]
  A --> G{Pipeline check:<br/>metric within limit?}
  G -- no --> S[Stop and alert]
  G -- yes --> T[Train]
```

## Proxies and "fairness through unawareness"

Removing the sensitive column does not remove bias. Postal code, first name, school or
shopping patterns can predict the removed attribute, and the model learns the same pattern
through them. Practical consequences:

- Keep the sensitive attribute **available for measurement** (in a separate, protected
  column), even if the model must not use it as an input.
- Look for proxies: features strongly correlated with (or predictive of) the sensitive
  attribute.
- Measure outcomes per group after training, because only that shows whether the model
  behaves differently.

```question
id: dq-q-proxy
prompt: A team removes the ethnicity column from a credit dataset, yet post-training metrics still show a large approval gap between ethnic groups. What is the most likely cause?
choices:
  - text: Other features, such as postal code, act as proxies for ethnicity
    correct: true
  - text: The model still reads the deleted column from the S3 object metadata
  - text: Clarify cannot measure bias for a column that is not a model input
    why: Clarify can use a facet column that the model does not use, which is exactly how to measure this.
  - text: Removing a column always increases bias
explanation: Correlated features carry the sensitive signal. Detect proxies, measure per-group outcomes, and mitigate in the data or the model.
```

## Bias in text and image data

The metrics are the same; the hard part is defining the facets, because a sentence or an image
has no "gender" column.

- **Attach metadata** to each item: the language or dialect of a text, the source, the region;
  for images the lighting, camera, background and, where it is lawful and consented, attributes
  of the people shown. Ground Truth can annotate such attributes, and Amazon Comprehend can
  detect the language of each text.
- Run the **same analysis** on the metadata table: representation per group (CI) and label
  rates per group (DPL).
- Check **labels** for labeler bias, for example sentiment labels that differ by dialect for the
  same meaning.
- For foundation models, also evaluate **outputs** for stereotyping and toxicity (Clarify
  foundation model evaluations and Bedrock evaluations, covered later).

## Mitigation

| Mitigation | When it helps |
|---|---|
| Collect more data for the under-represented group | Sampling bias; the best fix when possible |
| Oversample or reweight facet d in the **training** set | Imbalance between facets |
| Relabel with clearer guidelines and several reviewers | Historical or labeler bias |
| Remove or transform proxies | A feature carries the sensitive signal without being needed |
| Augment images or text for the minority group | Too few examples of a group or condition |
| Evaluate per group after training and adjust (thresholds, retraining) | Always, with legal and business review |

```card
id: dq-c-ci-dpl
front: How are CI and DPL computed?
back: CI = (n_a − n_d) / (n_a + n_d), the imbalance in facet sizes. DPL = q_a − q_d, the difference in the share of each facet with the positive label.
```

```card
id: dq-c-cdd
front: Which Clarify metric handles Simpson's paradox?
back: Conditional demographic disparity (CDD, method CDDL), which measures the disparity inside each subgroup of a group variable and averages it.
```

:::note
Clarify needs SageMaker processing containers, which the course emulator cannot run. The
**bias-imbalance** lab computes CI and DPL with plain Python, using the same formulas, and writes
a bias report to S3: the approach AWS now recommends for accounts without Clarify.
:::

```reflect
prompt: A hiring dataset has 70% male and 30% female applicants, and 25% of men but 12% of women were hired. Compute CI and DPL with women as facet d. Which mitigation would you try first, and what would you measure after training?
answer: "CI = (0.7 − 0.3) / 1.0 = 0.4. DPL = 0.25 − 0.12 = 0.13. The labels may encode historical bias, so first examine why the hire rates differ (relabel or review the outcome definition), and consider reweighting. After training, compare predicted positive rates (DPPL, disparate impact) and recall per group, and check proxies such as gaps in employment history."
```
