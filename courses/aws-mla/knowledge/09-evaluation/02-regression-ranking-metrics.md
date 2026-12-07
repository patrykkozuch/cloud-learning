---
title: Regression, forecasting, ranking and clustering metrics
minutes: 20
objectives:
  - Choose between MAE, RMSE, R-squared and percentage errors for regression
  - Read residual plots and compare models against a baseline
  - Evaluate probabilistic forecasts and ranked results
  - Judge clusters without labels
key_points:
  - "MAE is the average absolute error (robust to outliers); RMSE squares errors first, so large errors dominate"
  - "R-squared is the share of variance explained compared with predicting the mean; adjusted R-squared penalizes useless features"
  - "MAPE breaks down near zero actuals; WAPE or MAE are safer for intermittent demand"
  - "Probabilistic forecasts use weighted quantile loss; rankings use nDCG, MAP, MRR and precision@k"
  - "Always compare with a baseline: the mean, the last value, a seasonal naive forecast or the production model"
pretest: [ev-rmse-vs-mae, ev-r2]
---

Not every model returns a class. This lesson covers the metrics for numbers, forecasts, ranked
lists and clusters, and the habit that matters for all of them: comparing against a baseline.

## Regression metrics

| Metric | Formula (n predictions) | Read it as |
|---|---|---|
| MAE | mean of \|y − ŷ\| | Average error in the target's units; every unit of error counts the same |
| MSE | mean of (y − ŷ)² | Penalizes large errors heavily; in squared units |
| RMSE | √MSE | Like MSE, back in the target's units; sensitive to outliers |
| R-squared | 1 − SS_residual / SS_total | Share of variance explained vs predicting the mean (1 is perfect, 0 is no better than the mean, negative is worse) |
| Adjusted R-squared | R² corrected for the number of features | Comparing models with different feature counts |
| MAPE | mean of \|y − ŷ\| / \|y\| | Relative error; undefined at zero, unstable near zero |
| WAPE | Σ\|y − ŷ\| / Σ\|y\| | Relative error over the total; works with zeros |

**MAE or RMSE?** If a 20-minute delay is more than twice as bad as a 10-minute delay, RMSE
reflects that; if outliers are noise you don't want to chase, MAE is the better guide.

```question
id: ev-q-r2-negative
prompt: A new regression model has an R-squared of −0.15 on the test set. What does this mean?
choices:
  - text: It predicts worse than simply predicting the mean of the target
    correct: true
  - text: The target and the predictions are negatively correlated by 15%
  - text: The model is 15% better than the baseline
  - text: The value is impossible and indicates a bug
    why: R-squared is negative whenever the model's squared error exceeds the mean baseline's.
explanation: R-squared compares the model with the mean baseline; a negative value is a strong warning sign (leakage in training, a broken pipeline or a mismatched test set).
```

### Residual analysis

Plot **residuals** (actual − predicted) against predictions and against key features:

| Pattern | Meaning | Response |
|---|---|---|
| Random cloud around 0 | Healthy | |
| Funnel (spread grows with prediction) | Error grows with the target size | Log-transform the target, or model relative error |
| Curve | A non-linear effect the model misses | Add features or a more flexible model |
| Offset in one segment (region, product) | Systematic bias for that group | Add features, segment models, more data for the group |

## Forecasting metrics

| Metric | Use |
|---|---|
| RMSE, MAE, WAPE | Point forecasts |
| **Weighted quantile loss (wQL)** | Probabilistic forecasts at chosen quantiles (P10, P50, P90), as produced by DeepAR |
| MASE | Error scaled by a naive seasonal forecast; below 1 beats the naive method |

Backtest forecasts over several time windows (train up to a cutoff, forecast the next period,
move the cutoff) rather than a single split.

## Ranking and recommendation metrics

| Metric | Measures |
|---|---|
| Precision@k | Share of the top k that is relevant |
| Recall@k / hit rate | Share of relevant items found in the top k |
| MRR | How high the first relevant item ranks |
| MAP | Precision averaged over the positions of all relevant items |
| **nDCG** | Graded relevance with a discount for lower positions |

These are the same metrics used to evaluate RAG retrieval.

## Clustering

Without labels, judge clusters by **cohesion and separation**:

- **Silhouette score** (−1 to 1): how much closer points are to their own cluster than to the
  nearest other cluster.
- **Elbow method:** plot within-cluster distance against k and look for the bend.
- **Usefulness:** can the business describe and act on each segment? That is the real test.

## Baselines

A metric value means nothing alone. Compare every model with:

| Problem | Baseline |
|---|---|
| Classification | Majority class; a simple rule; logistic regression |
| Regression | Predict the mean or median |
| Forecasting | Last value or seasonal naive (same week last year) |
| Any problem in production | The current production model |

```question
id: ev-q-seasonal-baseline
prompt: A weekly retail demand forecast has strong yearly seasonality. Which baseline is most appropriate to show whether a new model adds value?
choices:
  - text: A seasonal naive forecast that uses the same week of the previous year
    correct: true
  - text: Predicting zero
  - text: Predicting the overall mean of all weeks
    why: It ignores seasonality, so even a weak model would beat it.
  - text: A random number
explanation: A strong baseline captures the obvious pattern; a model must beat it to justify its cost. MASE formalizes this comparison.
```

```card
id: ev-c-mae-rmse
front: How do MAE and RMSE differ?
back: MAE averages absolute errors (each unit of error counts the same, robust to outliers). RMSE averages squared errors before the square root, so large errors dominate.
```

```card
id: ev-c-r2
front: What does R-squared measure?
back: The share of the target's variance the model explains compared with always predicting the mean; 1 is perfect, 0 equals the mean baseline, negative is worse than it.
```

```reflect
prompt: A taxi-fare model has MAE $2.10 and RMSE $6.80 on the test set. What does the gap between the two tell you, and what would you look at next?
answer: "RMSE much larger than MAE means a minority of very large errors. Look at the largest residuals: are they long airport trips, surge pricing, data errors (zero distance, wrong GPS)? Check the residual plot by distance and time of day, fix data issues, add features for the segments with large errors, and decide whether the business cares more about typical error (MAE) or the rare large misses (RMSE)."
```
