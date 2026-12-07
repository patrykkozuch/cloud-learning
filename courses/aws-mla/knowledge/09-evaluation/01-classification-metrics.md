---
title: Classification metrics and thresholds
minutes: 25
objectives:
  - Build a confusion matrix and compute accuracy, precision, recall, specificity and F1
  - Read ROC and precision-recall curves and choose between ROC AUC and PR AUC
  - Choose a decision threshold from error costs or a recall or precision constraint
  - Average metrics across classes and check calibration
key_points:
  - "Precision = TP / (TP + FP): how many alerts are real. Recall = TP / (TP + FN): how many positives are found. Specificity = TN / (TN + FP)"
  - "F1 is the harmonic mean of precision and recall; F-beta weights recall beta times as much"
  - "ROC AUC measures ranking quality across thresholds; with rare positives, PR AUC shows differences that ROC AUC hides"
  - "The threshold is a business decision: minimize expected cost, or meet a constraint such as recall of at least 0.95"
  - "Macro averaging treats every class equally; micro and weighted averaging let large classes dominate"
pretest: [ev-precision-recall, ev-roc-auc]
labs: [evaluate-classifier]
---

A classifier outputs a score; a threshold turns the score into a decision; the business lives
with the consequences of every wrong decision. Evaluation connects those three.

## The confusion matrix

| | Predicted positive | Predicted negative |
|---|---|---|
| **Actually positive** | True positive (TP) | False negative (FN) |
| **Actually negative** | False positive (FP) | True negative (TN) |

| Metric | Formula | Question it answers |
|---|---|---|
| Accuracy | (TP + TN) / all | How often is the model right? (misleading for imbalanced data) |
| Precision | TP / (TP + FP) | When the model says "positive", how often is it right? |
| Recall (sensitivity, TPR) | TP / (TP + FN) | Of all actual positives, how many did it find? |
| Specificity (TNR) | TN / (TN + FP) | Of all actual negatives, how many did it clear? |
| False positive rate | FP / (FP + TN) = 1 − specificity | How often are negatives flagged? |
| F1 | 2 × P × R / (P + R) | Balance of precision and recall |
| F-beta | (1 + β²) × P × R / (β² × P + R) | β > 1 favors recall (F2), β < 1 favors precision (F0.5) |
| Log loss | Average negative log-likelihood of the true class | How good are the probabilities themselves? |

:::exam
Map the business sentence to the metric. "Don't miss any fraud / disease / defect" is
**recall**. "Every alert costs an investigator's time" is **precision**. "Don't flag healthy
people" is **specificity**. "Rank customers by risk" is **AUC**.
:::

## ROC and precision-recall curves

Moving the threshold from 1 to 0 traces two curves:

- **ROC curve:** true positive rate against false positive rate. **ROC AUC** is the
  probability that a random positive scores higher than a random negative: 0.5 is random, 1.0
  is perfect. It doesn't depend on the threshold or the class balance.
- **Precision-recall curve:** precision against recall. **PR AUC** (average precision) is
  much more sensitive when positives are rare, because precision collapses as false positives
  pile up among many negatives.

```mermaid
flowchart LR
  S[Scores on the<br/>validation set] --> T{Threshold}
  T -->|high| A[Few alerts:<br/>high precision,<br/>low recall]
  T -->|low| B[Many alerts:<br/>high recall,<br/>low precision]
```

## Choosing the threshold

The default 0.5 assumes both errors cost the same and the scores are calibrated. Two better
ways:

1. **Cost-based:** for each candidate threshold on the validation set, compute
   `FN × cost_FN + FP × cost_FP` and pick the minimum.
2. **Constraint-based:** "recall must be at least 0.95" - pick the **highest** threshold that
   still meets it, which gives the best precision under the constraint. Linear Learner can do this
   during training with `binary_classifier_model_selection_criteria` such as
   `precision_at_target_recall`.

Choose the threshold on **validation** data and report final metrics on the **test** set.

```question
id: ev-q-threshold-constraint
prompt: On the validation set, a medical model reaches recall 0.97 at threshold 0.20, 0.95 at 0.35 and 0.90 at 0.50. Regulators require recall of at least 0.95, and false alarms should be as few as possible. Which threshold should be used?
choices:
  - text: "0.35"
    correct: true
  - text: "0.20"
    why: It meets the constraint, but with more false positives than necessary.
  - text: "0.50"
    why: Recall 0.90 violates the requirement.
  - text: Whatever maximizes accuracy
explanation: The highest threshold that still meets the recall constraint gives the best precision (fewest false alarms) under it.
```

## More than two classes

For multiclass problems, compute precision, recall and F1 per class, then average:

| Averaging | How | Use when |
|---|---|---|
| Macro | Unweighted mean of per-class scores | Every class matters equally, including small ones |
| Micro | Pool all TP, FP, FN, then compute | Overall performance; equals accuracy for single-label multiclass |
| Weighted | Mean weighted by class frequency | Report reflects the class mix |

A multiclass **confusion matrix** shows which classes get confused with which: often the most
actionable view (merge classes, add features, label more examples of the confused pair).

## Calibration

A model is **calibrated** when its scores match observed frequencies: of all cases scored 0.8,
about 80% are positive. Calibration matters when scores are used as probabilities (expected
cost, pricing). Check it with a reliability plot; fix it with Platt scaling or isotonic
regression on validation data. Boosted trees and neural networks are often not calibrated out of
the box.

```question
id: ev-q-fbeta
prompt: A team wants one summary metric for a screening model that values recall twice as much as precision. Which metric fits?
choices:
  - text: F2 score (F-beta with beta = 2)
    correct: true
  - text: F0.5 score
    why: F0.5 weights precision more.
  - text: Accuracy
  - text: Specificity
explanation: F-beta weights recall beta times as much as precision; F1 weights them equally.
```

```card
id: ev-c-confusion-formulas
front: Give the formulas for precision, recall, specificity and F1.
back: Precision = TP/(TP+FP); recall = TP/(TP+FN); specificity = TN/(TN+FP); F1 = 2PR/(P+R).
```

```card
id: ev-c-roc-vs-pr
front: When is PR AUC more informative than ROC AUC?
back: When positives are rare. ROC AUC can stay high because the many true negatives keep the false positive rate low, while precision drops sharply.
```

```reflect
prompt: "A credit-card fraud model is evaluated on 1,000,000 transactions with 1,000 frauds. At threshold 0.5 it finds 700 frauds and raises 3,000 false alerts. Compute precision, recall and accuracy, and explain which you'd report to the fraud team and why."
answer: "TP 700, FN 300, FP 3,000, TN 996,000. Precision = 700 / 3,700 ≈ 0.19; recall = 0.70; accuracy = 996,700 / 1,000,000 ≈ 99.7%. Accuracy is meaningless here. Report recall (fraud caught), precision or alerts per day (investigator workload), and PR AUC, plus the cost-based threshold choice."
```
