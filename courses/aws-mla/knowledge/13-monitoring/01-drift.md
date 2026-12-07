---
title: Drift and how to measure it
minutes: 25
objectives:
  - Distinguish data drift, concept drift, prediction drift, label shift and data quality failures
  - Compute and interpret PSI, KS, chi-square and other drift statistics
  - Choose baselines, windows and thresholds, including for seasonal data
  - Design a drift pipeline that feeds alarms and retraining decisions
key_points:
  - "Data drift changes the inputs P(X); concept drift changes P(y given X); prediction drift changes the outputs; data quality failures are broken inputs"
  - "PSI over binned features: below 0.1 stable, 0.1 to about 0.2 moderate, above about 0.2 to 0.25 significant; KS or Wasserstein for numbers, chi-square or Jensen-Shannon for categories"
  - "With millions of rows, p-values flag trivial differences; alert on effect sizes such as PSI or the KS statistic instead"
  - "Baselines must represent normal for the period: training data, a recent stable window or the same season last year"
  - "A drift pipeline captures data, computes statistics per feature, publishes CloudWatch metrics and alarms, then routes events to people or retraining"
pretest: [mn-concept-drift, mn-psi]
labs: [drift-retraining]
---

A model is a snapshot of the world at training time. The world keeps moving, and monitoring
tells you when the snapshot no longer fits.

## Kinds of change

| Type | What changes | Example | Detect with |
|---|---|---|---|
| **Data drift** (covariate shift) | The input distribution, P(X) | A new market with larger orders | Feature distributions against a baseline |
| **Concept drift** | The relationship between inputs and label, P(y given X) | A new fraud tactic that looks normal | Model quality once labels arrive |
| **Prediction drift** | The distribution of model outputs | The share of flagged transactions doubles | Output distribution against a baseline |
| **Label shift** | The label distribution, P(y) | More defaults during a recession | Label rates as they arrive |
| **Data quality failure** | Inputs are broken: nulls, units, schema | An upstream release sends cents instead of dollars | Validation rules on completeness, ranges and types |

```mermaid
flowchart TD
  A[Drift or quality alert] --> B{Inputs valid?<br/>schema, nulls, ranges}
  B -- no --> C[Data quality failure<br/>fix upstream, don't retrain]
  B -- yes --> D{Which features moved,<br/>and how important are they?}
  D --> E{Labels available?}
  E -- yes --> F[Measure model quality<br/>retrain if it dropped]
  E -- not yet --> G[Watch prediction drift<br/>and business signals]
```

## Measuring drift

The **population stability index** compares the share of rows in each bin:
PSI = sum over bins of (actual share - expected share) x ln(actual share / expected share).

| Order value bin | Baseline share | Current share | Contribution |
|---|---|---|---|
| Under 20 | 0.30 | 0.20 | 0.041 |
| 20 to 50 | 0.40 | 0.35 | 0.007 |
| 50 to 100 | 0.20 | 0.25 | 0.011 |
| Over 100 | 0.10 | 0.20 | 0.069 |
| **PSI** | | | **0.128**, a moderate shift |

```python
import math


def psi(expected: list[float], actual: list[float], eps: float = 1e-4) -> float:
    """Population stability index from bin shares that each sum to 1."""
    total = 0.0
    for e, a in zip(expected, actual):
        e, a = max(e, eps), max(a, eps)  # empty bins would make the log undefined
        total += (a - e) * math.log(a / e)
    return total
```

Take bin edges from baseline quantiles (for example deciles) and apply the **same edges** to
current data, with open-ended first and last bins so new extremes are counted.

| Statistic | Feature type | Notes |
|---|---|---|
| PSI | Numeric (binned) or categorical | Interpretable conventional thresholds |
| Kolmogorov-Smirnov | Numeric | Largest gap between the two cumulative distributions |
| Wasserstein distance | Numeric | How far values moved, in the feature's own units |
| Chi-square test | Categorical | Compares category counts |
| Jensen-Shannon distance | Binned or categorical | Symmetric and bounded, unlike KL divergence |
| L-infinity distance | Categorical | The largest change in any category's share |
| Domain classifier | Many features at once | Train a model to tell baseline rows from current rows; an AUC well above 0.5 means drift |

```question
id: mn-q-psi-calc
prompt: A binary feature was "yes" for 50% of rows in the baseline and is "yes" for 70% of current rows. What is the PSI, to two decimal places?
choices:
  - text: "0.17"
    correct: true
  - text: "0.04"
  - text: "0.40"
    why: That is twice the difference in shares, not PSI.
  - text: "1.40"
explanation: (0.7 - 0.5) x ln(0.7/0.5) + (0.3 - 0.5) x ln(0.3/0.5) = 0.067 + 0.102 = 0.17, a moderate shift.
```

## Baselines, windows and thresholds

- **Baselines**: training data is the default; a recent known-good production window reflects
  real preprocessing; the same period last year handles seasonality.
- **Windows**: each window needs enough rows per bin; hourly windows react faster, daily
  windows are less noisy.
- **Thresholds**: start with conventions, then backtest on history to see how often alerts would
  have fired. Require persistence (for example two of three windows) and weigh features by
  importance, since drift in an unimportant feature matters less.

```question
id: mn-q-pvalue
prompt: An endpoint scores 2 million rows a day. A daily Kolmogorov-Smirnov test reports p below 0.001 for nearly every feature, although the distributions look almost identical. What should the team change?
choices:
  - text: Alert on an effect size such as the KS statistic, Wasserstein distance or PSI with a tuned threshold, rather than on the p-value
    correct: true
  - text: Retrain the model every day
    why: The model may be fine; the test is oversensitive.
  - text: Stop monitoring those features
  - text: Use a smaller significance level of 0.01
    why: With millions of rows, p-values stay tiny for trivial differences.
explanation: Large samples make statistically significant differences out of practically irrelevant ones, so alerts should depend on how big the change is.
```

## Leading and lagging indicators

**Leading indicators** (data quality, input drift, prediction drift, attribution drift) are
available immediately. **Lagging indicators** (accuracy, precision and recall, RMSE, business
KPIs) need ground truth, which may arrive days or months later and often partially. Monitor
both: leading indicators to react quickly, lagging ones to confirm real damage.

## A drift pipeline

```mermaid
flowchart LR
  EP[Endpoint<br/>data capture] --> S3[(S3, JSON Lines<br/>by hour)]
  S3 --> JOB[Scheduled job<br/>PSI per feature]
  BL[(Baseline<br/>bin edges and shares)] --> JOB
  JOB --> CW[CloudWatch metrics<br/>per model and feature]
  CW --> AL[Alarm<br/>PSI over 0.2 twice]
  JOB --> EB[EventBridge event<br/>drift report]
  EB --> RET[Retraining workflow<br/>with validation and gates]
  AL --> SNS[Notify the team]
```

```card
id: mn-c-drift-types
front: Data drift, concept drift, prediction drift or a data quality failure?
back: Data drift - input distribution changed. Concept drift - the input-label relationship changed (needs labels to confirm). Prediction drift - the output distribution changed. Data quality failure - inputs are broken (nulls, units, schema) and must be fixed upstream, not retrained on.
```

```card
id: mn-c-psi
front: How is PSI computed and read?
back: Sum over bins of (actual - expected) x ln(actual / expected), with bins from the baseline and the same edges for current data. Below 0.1 stable, 0.1 to about 0.2 moderate, above about 0.2 to 0.25 significant.
```

```reflect
prompt: "A credit model's PSI alarm fires for 'monthly income' after a mobile app release, while all other features are stable and labels arrive in 60 days. What would you check, in which order, and what would you do?"
answer: "First data quality: compare the raw income values from the new app version with the old one (units, missing values, default values, rounding) by client version. If the app sends broken values, fix the client or the feature pipeline and don't retrain. If the values are valid but the population changed (new customer segment), check the feature's importance and the prediction distribution, segment monitoring by app version, and decide with the business whether to retrain on recent data once enough labels exist, possibly with a temporary manual review for affected applications."
```
