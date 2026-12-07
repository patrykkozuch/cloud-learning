---
title: Experiments, baselines and comparing with production
minutes: 25
objectives:
  - Track runs reproducibly with SageMaker AI managed MLflow - parameters, metrics, artifacts, code and data versions
  - Select models without overfitting to the test set
  - Compare a candidate with the production model using offline evaluation, shadow tests and A/B tests
  - Record the baselines that later drift monitoring needs
key_points:
  - "Log for every run: hyperparameters, metrics, artifacts, code version, data version and environment; MLflow on SageMaker AI hosts this as a managed tracking server or a serverless MLflow app"
  - "Registering an MLflow model also registers it in the SageMaker Model Registry, linking experiments to deployable versions"
  - "Choose among runs on validation data and report the test result once; reusing the test set to pick models makes it optimistic"
  - "Shadow tests send a copy of live traffic to a candidate without affecting users (latency, errors, prediction differences); A/B tests split real traffic to measure business impact"
  - "Save training-data statistics and evaluation metrics as baselines for drift and quality monitoring"
pretest: [ev-mlflow-logging, ev-shadow-test]
---

A single good result is an anecdote. An ML engineer needs to know which code, data and settings
produced it, whether it beats what is running today, and how it will be monitored once deployed.

## Experiment tracking with MLflow on SageMaker AI

SageMaker AI hosts **MLflow** for tracking experiments: a managed **tracking server** that you
size and start, or a **serverless MLflow app** that scales on its own. Studio shows runs side by
side, and MLflow 3 adds **tracing** for generative AI applications (each prompt, retrieval
and tool call as a span).

```python
import mlflow

mlflow.set_tracking_uri(TRACKING_SERVER_ARN)   # with the sagemaker-mlflow plugin installed
mlflow.set_experiment("churn-xgboost")

with mlflow.start_run(run_name="depth6-eta0.1"):
    mlflow.log_params({"max_depth": 6, "eta": 0.1, "num_round": 400})
    mlflow.set_tags({"git_commit": GIT_SHA,
                     "train_data": "s3://ml-data/churn/2026-12-01/train/"})
    model = train(params)
    mlflow.log_metrics({"validation_auc": 0.912, "validation_logloss": 0.231})
    mlflow.log_artifact("reports/confusion_matrix.png")
    mlflow.xgboost.log_model(model, name="model", registered_model_name="churn")
```

| Log | Why |
|---|---|
| Hyperparameters | Compare runs and reproduce them |
| Metrics, per epoch and final | See convergence and pick the best run |
| Artifacts (model, plots, evaluation report) | Inspect and deploy what you tested |
| Code version (Git commit) and environment (image, packages) | Reproduce the exact training |
| Data version (S3 path with a date or version, dataset hash) | Know what the model learned from |

Registering a model in MLflow also creates a version in the **SageMaker Model Registry**, where
approval status and deployment pipelines take over (covered in the MLOps module). The older
SageMaker Experiments feature is superseded by managed MLflow in the current Studio.

```question
id: ev-q-test-reuse
prompt: A team ran 200 tuning and feature experiments and each time checked the test-set AUC to decide what to try next. The chosen model's test AUC is 0.93, but production AUC is 0.87. What went wrong?
choices:
  - text: The test set was used for model selection, so its score became optimistic; selection should use validation data and the test set only once at the end
    correct: true
  - text: AUC can't be compared between test and production
  - text: 200 experiments are too few
  - text: The production data must be mislabeled
    why: Possible, but the procedure already explains an optimistic estimate.
explanation: Every decision made by looking at a dataset fits the model a little to that dataset. Keep a holdout the selection process never sees, or use cross-validation for selection.
```

## Comparing with production

```mermaid
flowchart LR
  O[Offline evaluation<br/>same test set as<br/>production model] --> S[Shadow test<br/>copy of live traffic,<br/>no user impact]
  S --> AB[A/B test<br/>share of real traffic,<br/>business metric]
  AB --> F[Full rollout]
```

| Stage | What it shows | What it can't show |
|---|---|---|
| **Offline evaluation** on the same test set as the production model | Metric difference on historical data | Behavior on today's traffic; business impact |
| **Shadow test** (shadow variant on a SageMaker AI real-time endpoint) | Latency, errors and prediction differences on live requests; users only see production responses | How users react |
| **A/B test** (production variants with traffic weights) | Effect on business metrics (clicks, purchases, losses) | Nothing without enough traffic and time for statistical significance |

In a shadow test, SageMaker AI copies a share of requests to the shadow variant and logs its
responses with data capture; you compare them with production's in the console or from the
captured data before promoting it. Deployment strategies (canary, linear, blue/green) are
covered in the MLOps module.

```question
id: ev-q-shadow-limits
prompt: A shadow test of a new pricing model shows equal latency, no errors and predictions within 3% of production for 95% of requests. What can the team still NOT conclude from the shadow test?
choices:
  - text: Whether the new prices change customers' purchase behavior
    correct: true
  - text: Whether the new model can handle production load
  - text: How often the two models disagree
  - text: Whether the new model returns errors on real requests
explanation: Shadow responses never reach users, so business impact needs an A/B test.
```

## Baselines for monitoring

The evaluation phase also produces the references that production monitoring compares against:

- **Data baseline:** statistics and constraints of the training data (types, ranges,
  distributions, missing rates). Drift detection compares live inputs with it.
- **Quality baseline:** evaluation metrics on the test set (AUC, RMSE) that live metrics are
  compared with once ground truth arrives.
- **Bias and explainability baselines:** facet metrics and SHAP importance at release, to
  detect bias drift and changes in what drives predictions.

Store them with the model version (artifacts in MLflow, model card, Model Registry metadata) so
every deployment knows its references. The monitoring module uses them.

```card
id: ev-c-mlflow-tracking
front: What should experiment tracking record for each training run?
back: Hyperparameters, metrics, artifacts (model, reports), code version, data version and environment, so any result can be compared and reproduced.
```

```card
id: ev-c-shadow-vs-ab
front: Shadow test or A/B test?
back: Shadow test - copy live traffic to the candidate, users see only production; measures latency, errors and prediction differences safely. A/B test - real users get each variant; measures business impact.
```

```reflect
prompt: You inherit a churn model in production and a promising new one from a colleague's notebook with "AUC 0.94" in a cell output. Describe how you would establish whether the new model should replace the old one.
answer: "Reproduce the new model as a tracked run (code commit, data version, parameters, MLflow logging). Evaluate both models on the same recent holdout set the new model never saw, with the same metrics and per-segment slices. If it wins, deploy it as a shadow variant to compare latency, errors and prediction differences on live traffic, then run an A/B test on retention outcomes. Record baselines and a model card before full rollout."
```
