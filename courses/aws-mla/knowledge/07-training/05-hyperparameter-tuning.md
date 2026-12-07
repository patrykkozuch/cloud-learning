---
title: Automatic model tuning
minutes: 25
objectives:
  - Configure a SageMaker AI hyperparameter tuning job with an objective metric, parameter ranges and scaling types
  - Choose between Bayesian, random, grid and Hyperband strategies
  - Control cost with limits, early stopping, completion criteria and warm start
  - Apply practical tuning habits that make results reliable
key_points:
  - "A tuning job runs many training jobs and optimizes one objective metric (for example validation:auc, Maximize) emitted by those jobs"
  - "Ranges are continuous, integer or categorical; use logarithmic scaling for values spanning orders of magnitude (learning rate, regularization) and reverse logarithmic for values near 1"
  - "Bayesian (default) learns from finished jobs; random parallelizes freely; grid covers categorical values exhaustively; Hyperband stops weak jobs early using intermediate metrics"
  - "Limit MaxNumberOfTrainingJobs and MaxParallelTrainingJobs; add early stopping, a target objective value or convergence detection to stop sooner"
  - "Warm start reuses up to five earlier tuning jobs: IdenticalDataAndAlgorithm or TransferLearning"
pretest: [tr-bayesian, tr-log-scale]
---

**Parameters** are what training learns (weights, tree splits). **Hyperparameters** are the
settings you choose before training: learning rate, tree depth, regularization strength,
batch size. They can change results more than the choice of algorithm, and the best values
depend on your data. **SageMaker AI automatic model tuning (AMT)** searches for them by
running many training jobs and comparing a metric.

## Anatomy of a tuning job

```mermaid
flowchart LR
  C[Tuning config:<br/>objective, ranges,<br/>strategy, limits] --> T{Tuning job}
  T --> J1[Training job 1]
  T --> J2[Training job 2]
  T --> J3[Training job n]
  J1 & J2 & J3 -->|validation:auc| T
  T --> B[Best training job<br/>and its model]
```

```python
tuning_config = {
    "Strategy": "Bayesian",
    "HyperParameterTuningJobObjective": {"Type": "Maximize", "MetricName": "validation:auc"},
    "ResourceLimits": {"MaxNumberOfTrainingJobs": 40, "MaxParallelTrainingJobs": 4},
    "ParameterRanges": {
        "ContinuousParameterRanges": [
            {"Name": "eta", "MinValue": "0.01", "MaxValue": "0.3", "ScalingType": "Logarithmic"},
            {"Name": "subsample", "MinValue": "0.5", "MaxValue": "1.0", "ScalingType": "Linear"},
        ],
        "IntegerParameterRanges": [
            {"Name": "max_depth", "MinValue": "3", "MaxValue": "10", "ScalingType": "Auto"},
        ],
        "CategoricalParameterRanges": [],
    },
    "TrainingJobEarlyStoppingType": "Auto",
}
# sm.create_hyper_parameter_tuning_job(HyperParameterTuningJobName="churn-xgb-tune",
#     HyperParameterTuningJobConfig=tuning_config, TrainingJobDefinition={...})
```

- The **objective metric** must be emitted by every training job: built-in algorithms
  publish theirs (`validation:auc`, `validation:rmse`); script-mode jobs need **metric
  definitions**. Always tune on a **validation** metric, never on training or test data.
- Hyperparameters that don't change go in the training job definition as **static**
  hyperparameters.

### Scaling types

| Scaling | Samples evenly in | Use for |
|---|---|---|
| Linear | The raw range | Ranges within one order of magnitude (subsample 0.5-1.0) |
| Logarithmic | Log space (values must be > 0) | Learning rates, regularization strengths (0.0001-1) |
| Reverse logarithmic | Log space of (1 − value) | Values close to 1, such as momentum 0.9-0.9999 |
| Auto | SageMaker AI chooses | When unsure |

## Search strategies

| Strategy | How it searches | Choose it when |
|---|---|---|
| **Bayesian** (default) | Models the relationship between hyperparameters and the objective, picks promising points | Limited budget; each job is expensive |
| **Random** | Independent random samples | Many parallel jobs; a fast, unbiased baseline |
| **Grid** | Every combination of **categorical** values | Few discrete options you want covered exhaustively |
| **Hyperband** | Starts many configurations with small budgets and continues only the best, using intermediate metrics | Iterative training (deep learning, boosting) that reports metrics per epoch; has its own early stopping |

:::exam
With Bayesian optimization, **parallelism has a cost**: jobs running at the same time can't learn
from each other's results. Running all jobs in parallel finishes fastest but makes the search
roughly random. Grid search accepts only categorical ranges.
:::

```question
id: tr-q-grid
prompt: A team wants to try every combination of three optimizers ("sgd", "adam", "adamw") and two batch sizes ("32", "64"), and nothing else. Which strategy and range type fit?
choices:
  - text: Grid search with categorical parameter ranges
    correct: true
  - text: Bayesian optimization with continuous ranges
    why: Optimizer names aren't continuous values, and Bayesian sampling doesn't guarantee every combination.
  - text: Hyperband with integer ranges
  - text: Random search with 2 jobs
explanation: Grid search covers all combinations of categorical values exactly once, here six training jobs.
```

## Spending less on tuning

| Control | Effect |
|---|---|
| `MaxNumberOfTrainingJobs`, `MaxParallelTrainingJobs`, `MaxRuntimeInSeconds` | Hard limits on jobs and time |
| `TrainingJobEarlyStoppingType: Auto` | Stops training jobs whose intermediate objective is worse than earlier jobs at the same point (not used with Hyperband, which stops jobs itself) |
| Completion criteria | `TargetObjectiveMetricValue` (stop when good enough), best objective not improving for N jobs, or convergence detection |
| **Warm start** | Starts from up to five earlier tuning jobs: `IdenticalDataAndAlgorithm` when only ranges or limits change, `TransferLearning` when the data or algorithm version changed |
| **Autotune** | Lets AMT choose the strategy, ranges and limits from a short configuration |
| Managed spot training | Each tuning training job can run on Spot capacity |

```question
id: tr-q-target-value
prompt: The business needs a model with validation AUC of at least 0.92, and tuning should stop as soon as any job reaches it to save cost. What should the team configure?
choices:
  - text: A tuning job completion criterion with TargetObjectiveMetricValue of 0.92
    correct: true
  - text: MaxParallelTrainingJobs of 1
    why: That limits parallelism; it doesn't stop at a target.
  - text: TrainingJobEarlyStoppingType set to Off
  - text: Grid search
explanation: Completion criteria end the tuning job early, when the target is reached, when the best objective stops improving, or when the search converges.
```

## Habits that make tuning trustworthy

- **Tune a few impactful hyperparameters** first (learning rate, depth, regularization);
  tuning everything at once wastes jobs.
- **Start with wide, log-scaled ranges**, then narrow them with a warm-started second job.
- **Keep a test set out of tuning.** After many jobs, the best validation score is
  optimistic; confirm on data the tuning never saw.
- **Fix random seeds** and record each job's hyperparameters, data version and metrics, for
  example with SageMaker AI managed MLflow (the evaluation module covers experiment tracking).
- **Deploy the best training job's model artifact**, not a re-run with the same values, so
  what you tested is what you ship.

```card
id: tr-c-tuning-strategies
front: Which SageMaker AI tuning strategy fits which situation?
back: Bayesian for limited budgets (learns from finished jobs); random for many parallel jobs; grid for exhaustive categorical combinations; Hyperband for iterative training with per-epoch metrics, stopping weak jobs early.
```

```card
id: tr-c-scaling-types
front: When do you use logarithmic and reverse logarithmic scaling for a range?
back: Logarithmic for positive values spanning orders of magnitude (learning rate 0.0001-0.1); reverse logarithmic for values very close to 1 (momentum 0.9-0.9999).
```

:::note
The course emulator can't run tuning jobs. In the **script-mode-training** lab, the metric
definition you write and test is the same one a tuning job would use as its objective.
:::

```reflect
prompt: Design a tuning job for an XGBoost churn model with a budget of 60 jobs that must finish within 4 hours. Which hyperparameters, ranges, scaling, strategy, parallelism and stopping rules would you use?
answer: "Bayesian strategy, objective validation:auc (Maximize). Ranges: eta 0.01–0.3 (logarithmic), max_depth 3–10 (integer), min_child_weight 1–10, subsample and colsample_bytree 0.5–1.0 (linear), alpha and lambda 0.001–10 (logarithmic); static num_round high with early_stopping_rounds. MaxNumberOfTrainingJobs 60, MaxParallelTrainingJobs 4–6 to keep Bayesian learning while meeting the time limit, MaxRuntimeInSeconds 14,400, TrainingJobEarlyStoppingType Auto, managed spot training, and a test set kept out of tuning."
```
