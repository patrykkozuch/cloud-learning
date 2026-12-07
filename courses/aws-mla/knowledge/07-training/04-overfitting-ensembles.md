---
title: Overfitting, ensembles and forgetting
minutes: 25
objectives:
  - Diagnose underfitting and overfitting from training and validation metrics
  - Apply regularization - L1, L2, dropout, early stopping, augmentation and simpler models - to reduce variance
  - Combine models with bagging, boosting and stacking, and weigh their cost
  - Use transfer learning and limit catastrophic forgetting when fine-tuning
key_points:
  - "Underfitting (high bias): training and validation errors are both high; overfitting (high variance): training error is low and validation error much higher"
  - "L1 drives weights to exactly zero (feature selection); L2 (weight decay) shrinks all weights; dropout, early stopping and augmentation regularize neural networks"
  - "Bagging averages independent models to reduce variance; boosting adds models sequentially to reduce bias; stacking trains a meta-model on out-of-fold predictions"
  - "Ensembles usually improve accuracy at the cost of latency, cost and explainability"
  - "Catastrophic forgetting: fine-tuning on narrow data erases general skills; mitigate with LoRA, lower learning rates, fewer epochs and mixing in general data"
pretest: [tr-overfitting-signs, tr-bagging-boosting]
labs: [script-mode-training]
---

A model's job is to **generalize**: to perform on data it has never seen. Training error alone
says nothing about that. The gap between training and validation performance is the signal
you manage throughout model development.

## Bias, variance and the two failure modes

| | Underfitting (high bias) | Good fit | Overfitting (high variance) |
|---|---|---|---|
| Training error | High | Low | Very low |
| Validation error | High, close to training | Low, close to training | Much higher than training |
| Cause | Model too simple, weak features, too much regularization | | Model too complex for the data, too little data, training too long |
| Fix | More capacity, better features, less regularization, train longer | | Regularize, simplify, more data, early stopping |

**Learning curves** (error against the number of training examples) show which side you're on:
if validation error is still falling as data grows, more data will help; if both curves have
flattened at a high error, the model needs more capacity or better features.

## The regularization toolbox

| Technique | How it works | Typical knob |
|---|---|---|
| **L1** (lasso) | Penalizes absolute weights; many become exactly zero | `l1` in Linear Learner, `alpha` in XGBoost |
| **L2** (ridge, weight decay) | Penalizes squared weights; all shrink, none vanish | `wd` in Linear Learner, `lambda` in XGBoost, weight decay in AdamW |
| **Early stopping** | Stop when the validation metric stops improving | `early_stopping_rounds` (XGBoost), patience in a training loop |
| **Dropout** | Randomly disables units during training | Dropout rate 0.1-0.5 |
| **Data augmentation** | More varied training examples | Image transforms, text paraphrases |
| **Simpler model** | Fewer parameters or shallower trees | `max_depth`, `min_child_weight`, fewer layers |
| **Feature selection** | Removes noisy or redundant features | Importance, correlation, L1 |
| **More data** | The most reliable cure for variance | Collection, labeling, augmentation |

```question
id: tr-q-l1
prompt: A linear model uses 800 features, and the team suspects most are irrelevant. It wants a model that keeps only the useful ones. Which regularization fits?
choices:
  - text: L1 regularization, which drives the weights of unhelpful features to exactly zero
    correct: true
  - text: L2 regularization
    why: L2 shrinks weights but rarely makes them exactly zero.
  - text: Dropout
    why: Dropout is a neural network technique and doesn't select features.
  - text: A higher learning rate
explanation: L1 performs implicit feature selection; elastic net combines L1 and L2 when correlated features should be kept together.
```

```card
id: tr-c-l1-l2
front: What is the difference between L1 and L2 regularization?
back: L1 penalizes absolute weights and sets many to exactly zero (sparse models, feature selection). L2 penalizes squared weights and shrinks all of them smoothly (weight decay).
```

## Ensembles

| Method | How | Main effect | Example |
|---|---|---|---|
| **Bagging** | Train models independently on bootstrap samples, average or vote | Lower variance | Random forest |
| **Boosting** | Train models sequentially, each focusing on the previous errors | Lower bias (and strong accuracy) | XGBoost, LightGBM, CatBoost |
| **Stacking** | A meta-model learns how to combine base models from their out-of-fold predictions | Uses the strengths of diverse models | AutoGluon-Tabular's multi-layer stacking |
| **Voting / averaging** | Average predictions of different models | Simple variance reduction | Averaging a tree model and a neural network |

Ensembles win competitions, but each member adds inference latency, cost and complexity, and
the combination is harder to explain. In production, use one only if the gain is worth it on
your metric. SageMaker Autopilot (in Canvas) offers an *ensembling* mode built on AutoGluon.
Serving several models behind one endpoint is covered in the deployment module.

## Transfer learning and catastrophic forgetting

**Transfer learning** starts from a model pre-trained on a large dataset and adapts it to your
task. With little labeled data, freeze the early layers (general features such as edges or
word meanings) and train only the last layers; with more data, fine-tune more layers with a low
learning rate.

Fine-tuning has a known side effect: **catastrophic forgetting**. Training only on narrow data
overwrites knowledge the model had, so a model tuned on legal Q&A may lose general writing or
reasoning skills.

| Mitigation | Why it works |
|---|---|
| Parameter-efficient fine-tuning (**LoRA**, adapters) | Trains small added matrices; the base weights stay frozen |
| Lower learning rate, fewer epochs | Smaller changes to existing weights |
| **Data mixing** (replay) | Keeps general examples in the training data |
| Evaluate on a general benchmark too | Detects forgetting before release |

The same idea applies to classic models retrained on new data only: they can forget older
patterns, which is why retraining usually uses a window that includes older data.

```question
id: tr-q-transfer
prompt: A team has only 2,000 labeled images of 5 types of machine defects. What is the most effective modeling approach?
choices:
  - text: Fine-tune a model pre-trained on a large image dataset, freezing most early layers and training the last layers
    correct: true
  - text: Train a large convolutional network from scratch
    why: 2,000 images are far too few to learn visual features from scratch; the model would overfit.
  - text: Use K-Means on the raw pixels
  - text: Train a linear model on the raw pixels
explanation: Pre-trained features (edges, textures, shapes) transfer well; only the task-specific layers need your small dataset. Image augmentation helps further.
```

```card
id: tr-c-catastrophic-forgetting
front: What is catastrophic forgetting, and how do you limit it?
back: A fine-tuned model loses general abilities it had because narrow training overwrote them. Limit it with LoRA or adapters, a lower learning rate and fewer epochs, mixing general data into training, and evaluating on general benchmarks.
```

```reflect
prompt: An XGBoost fraud model has training AUC 0.995 and validation AUC 0.86 with max_depth 12, eta 0.3 and 1,000 rounds without early stopping. List the changes you would try, in order.
answer: "This is overfitting. Turn on early stopping on validation AUC (early_stopping_rounds 20–50), lower eta to 0.05–0.1 with more rounds, reduce max_depth (4–6) and raise min_child_weight, add subsample and colsample_bytree around 0.8, and add L1/L2 (alpha, lambda). Then run automatic model tuning over these ranges and confirm the gain on a held-out test set."
```
