---
title: Explaining and debugging models
minutes: 25
objectives:
  - Explain models globally and per prediction with feature importance, SHAP values and partial dependence plots
  - Compute post-training bias metrics such as DPPL and disparate impact
  - Find where a model fails with error analysis by segment, and debug training convergence
  - Document models for governance with SageMaker Model Cards
key_points:
  - "Global explanations describe the model overall (feature importance, mean absolute SHAP, partial dependence); local explanations describe one prediction (SHAP values)"
  - "SHAP splits a prediction into additive feature contributions relative to a baseline; TreeSHAP is fast for tree models, KernelSHAP works for any model"
  - "Post-training bias compares predictions across facets: DPPL = q'a − q'd, DI = q'd / q'a (0.8 is a common warning line), plus differences in accuracy, recall and acceptance"
  - "Slice metrics by segment (region, device, facet) to find hidden failures that an overall metric averages away"
  - "SageMaker Clarify computes SHAP and bias reports but closed to new customers in July 2026; the open-source SHAP library and plain metric code do the same"
pretest: [ev-shap-local, ev-disparate-impact]
---

A good metric says the model works on average. Explanations say **why** it predicts what it
predicts, and error analysis says **where** it doesn't work. Both are required in regulated
domains and both are the fastest way to find bugs, leakage and bias.

## Global and local explanations

| Question | Technique | Scope |
|---|---|---|
| Which features matter most overall? | Feature importance (gain, permutation importance), mean absolute SHAP | Global |
| How does the prediction change as one feature changes? | Partial dependence plot (PDP), individual conditional expectation (ICE) | Global (PDP) or per instance (ICE) |
| Why did *this* applicant get *this* score? | SHAP values for one prediction | Local |
| What would have to change for a different outcome? | Counterfactual explanations | Local |

**Permutation importance** shuffles one feature on validation data and measures how much the
metric drops; it is model-agnostic and reflects real predictive value. Gain-based importance
from trees is quick but can overrate high-cardinality features.

## SHAP values

SHAP (SHapley Additive exPlanations) assigns each feature a contribution so that:

```text
prediction = baseline (average prediction) + sum of feature contributions
```

For a declined loan: baseline score 0.30, `debt_to_income` +0.25, `missed_payments` +0.15,
`years_employed` −0.05 → score 0.65, above the 0.5 threshold. Each applicant gets their own
contributions (local); averaging absolute contributions over many rows gives global importance.

- **TreeSHAP** computes exact values quickly for tree ensembles (XGBoost can output them
  directly with `pred_contribs=True`).
- **KernelSHAP** works with any model by sampling feature combinations against a **baseline**
  dataset, which makes it slower and the choice of baseline important.

```question
id: ev-q-permutation
prompt: After shuffling the values of the feature "account_age" in the validation set, a model's AUC drops from 0.88 to 0.71. Shuffling "browser_type" changes AUC by less than 0.001. What does this show?
choices:
  - text: The model relies heavily on account_age and barely on browser_type
    correct: true
  - text: browser_type is the most important feature
  - text: account_age is causing the model to overfit
    why: Importance shows reliance, not overfitting; check validation versus training performance for that.
  - text: The model must be retrained without account_age
explanation: Permutation importance measures how much predictive performance depends on each feature; a near-zero drop suggests the feature could be removed.
```

## Post-training bias

After training, compare **predictions** across facets (facet d is the sensitive group, facet a
everyone else; q' is the share of positive predictions):

| Metric | Formula / meaning |
|---|---|
| Difference in positive proportions in predicted labels (DPPL) | q'a − q'd |
| Disparate impact (DI) | q'd / q'a; a value below 0.8 is a common warning line (the "four-fifths rule") |
| Accuracy difference (AD) | Accuracy on facet a − accuracy on facet d |
| Recall difference (RD) | Recall on facet a − recall on facet d |
| Difference in conditional acceptance / rejection (DCA, DCR) | Whether one facet gets more positives (or rejections) than its labels justify |
| Treatment equality (TE) | Difference in the ratio of false negatives to false positives |
| Flip test (FT) | How often predictions change when a member of facet d is compared with similar members of facet a |

With approval rates of 30% (facet d) and 50% (facet a): DPPL = 0.2 and DI = 0.6.

:::warning Availability in 2026
SageMaker Clarify computes SHAP explanations (also online, on endpoints) and these bias
metrics, but it closed to new customers on 30 July 2026. Existing accounts keep using it, and
the exam guide still names it. New projects use the open-source **SHAP** library (the engine
Clarify uses) and compute the published bias formulas with pandas or scikit-learn.
:::

## Error analysis

An overall metric averages away failures. Slice the evaluation:

- **By segment:** region, product, device, customer tier, language, facet. A model with 92%
  accuracy may have 70% in one region.
- **By error type:** which classes are confused; which inputs give the largest regression
  errors.
- **The worst examples:** read them. Mislabeled data, broken features and leakage show up
  here first.

```question
id: ev-q-segment
prompt: A fraud model's overall recall is 0.85, but recall on transactions made with a newly launched mobile app is 0.40. What is the best next step?
choices:
  - text: Investigate the mobile-app segment - missing or differently encoded features, too few training examples - and add data or features for it
    correct: true
  - text: Ignore it, because overall recall is good
  - text: Raise the global threshold
    why: That lowers recall everywhere.
  - text: Retrain with more epochs
explanation: Segment-level evaluation finds problems that averages hide; new channels often differ in data and need their own examples.
```

## Debugging training convergence

| Symptom | Check |
|---|---|
| Loss is NaN or explodes | Learning rate, gradient clipping, missing or infinite input values, division by zero in custom losses |
| Loss doesn't decrease | Learning rate too low or too high, labels misaligned with inputs, a bug in data shuffling, frozen layers |
| Validation far worse than training | Overfitting, or a difference between how training and validation data were processed |
| Validation better than training | Regularization active only in training (dropout), or leakage into validation |

Log loss, learning rate, gradient norms and system metrics during training (CloudWatch metrics
from metric definitions, TensorBoard or SageMaker AI managed MLflow). SageMaker Debugger's
built-in rules watch for these patterns automatically for accounts that already use it; like
Clarify, it closed to new customers in July 2026.

## Documenting models

**SageMaker Model Cards** record a model's intended use, risk rating, training details,
evaluation results, explainability and bias findings, and owners, linked to the model version
in the **Model Registry** and exportable for auditors. The **Model Dashboard** gives an
overview of models in production.

```card
id: ev-c-shap
front: What do SHAP values tell you?
back: How much each feature pushed one prediction up or down from a baseline (the average prediction); contributions add up to the prediction. Averaged absolute values give global importance.
```

```card
id: ev-c-post-training-bias
front: How are DPPL and disparate impact computed?
back: DPPL = q'a − q'd (difference in positive prediction rates); DI = q'd / q'a (ratio; below 0.8 is a common warning line). q' is the share of positive predictions in a facet.
```

```reflect
prompt: A regulator asks a bank to show that its credit model is explainable and not biased against applicants over 60. Which analyses would you run, and what would you put in the model card?
answer: "Global explanation (mean absolute SHAP, partial dependence for key features), local SHAP explanations for declined applicants, and post-training bias metrics with age over 60 as facet d (DPPL, DI, recall and accuracy differences, plus a check for proxies of age). The model card records intended use, data sources, evaluation results per segment, the bias metrics and thresholds, known limitations, and owners."
```
