---
title: How models learn
minutes: 25
objectives:
  - Describe training as minimizing a loss with gradient descent, and pick the loss for a task
  - Calculate steps from dataset size, batch size and epochs, and explain how batch size affects memory, speed and stability
  - Diagnose learning-rate and convergence problems from loss curves
  - Fix vanishing and exploding gradients and other convergence issues
key_points:
  - "Training repeats: predict a batch, measure the loss, compute gradients, update the weights by learning rate × gradient"
  - "Steps per epoch = examples / batch size; total steps = epochs × steps per epoch"
  - "Too high a learning rate makes the loss oscillate or explode; too low makes it crawl; warmup and decay schedules help"
  - "Larger batches use more memory and give smoother gradients but fewer updates per epoch; gradient accumulation simulates large batches"
  - "Vanishing or exploding gradients are fixed with ReLU-type activations, normalization, residual connections, good initialization and gradient clipping"
pretest: [tr-epochs-steps, tr-learning-rate-high]
labs: [script-mode-training]
---

Every model you train on SageMaker AI, from logistic regression to a fine-tuned LLM, learns the
same way: it makes predictions, measures how wrong they are with a **loss function**, and
nudges its weights in the direction that reduces the loss. Knowing this loop is what lets you
read a loss curve and fix a training run that goes wrong.

## The training loop

```mermaid
flowchart LR
  B[Take a batch] --> P[Forward pass:<br/>predictions]
  P --> L[Loss:<br/>how wrong?]
  L --> G[Backward pass:<br/>gradients]
  G --> U[Update weights:<br/>w = w − lr × gradient]
  U --> B
```

| Task | Typical loss |
|---|---|
| Regression | Mean squared error (MSE); mean absolute error or Huber loss when outliers should count less |
| Binary classification | Binary cross-entropy (log loss) |
| Multiclass classification | Categorical cross-entropy over a softmax |
| Quantile forecasts | Quantile (pinball) loss |
| Embeddings, retrieval | Contrastive losses |
| Language models | Cross-entropy of the next token |

The **optimizer** decides how gradients become updates. Plain stochastic gradient descent
(SGD) uses the gradient of each mini-batch; **momentum** smooths updates across steps; **Adam**
and **AdamW** adapt the step size per weight and are the default for deep learning and
transformers.

## Epochs, steps and batch size

- A **batch** is the set of examples used for one update.
- A **step** (iteration) is one update.
- An **epoch** is one pass over the whole training set.

```text
steps per epoch = number of examples / batch size
total steps     = epochs × steps per epoch
```

With 50,000 examples and a batch size of 500, an epoch has 100 steps, and 10 epochs make 1,000
steps. Fine-tuning jobs on Amazon Bedrock and SageMaker AI expose the same three knobs
(epochs, batch size, learning rate), so these trade-offs apply to foundation models too.

| Batch size | Effect |
|---|---|
| Larger | More memory per step, smoother gradient estimates, fewer updates per epoch, better hardware use; very large batches can generalize worse and often need a higher learning rate |
| Smaller | Less memory, noisier updates (sometimes helps generalization), more steps per epoch, slower on GPUs |

When a batch doesn't fit in memory, **gradient accumulation** adds up gradients over several
small batches before updating, and **mixed precision** (bf16 or fp16) halves the memory per
value.

```question
id: tr-q-batch-double
prompt: An engineer doubles the batch size from 128 to 256 and keeps everything else the same. What happens to the number of steps per epoch?
choices:
  - text: It halves
    correct: true
  - text: It doubles
  - text: It stays the same
    why: The same examples are split into batches twice as large, so there are half as many batches.
  - text: It depends on the learning rate
explanation: Steps per epoch = examples / batch size. With fewer updates per epoch, the learning rate or number of epochs often needs adjusting.
```

## The learning rate

The learning rate scales every update. It is the most important hyperparameter of gradient
training.

| Symptom in the loss curve | Likely cause | Fix |
|---|---|---|
| Loss jumps around, rises or becomes NaN | Learning rate too high | Lower it, add warmup, clip gradients |
| Loss falls very slowly and smoothly | Learning rate too low | Raise it, or use a schedule |
| Loss drops, then plateaus early at a high value | Too low a rate, too simple a model, or poor features | Tune the rate; add capacity or features |
| Loss spikes at the start of fine-tuning | Large early updates damage pre-trained weights | Lower peak rate with warmup |

**Schedules** change the rate during training: **warmup** increases it over the first steps,
then **decay** (step, linear or cosine) lowers it so the model settles into a minimum.

```card
id: tr-c-lr-symptoms
front: How does the loss curve look when the learning rate is too high, and when it is too low?
back: Too high - the loss oscillates, rises or becomes NaN. Too low - the loss decreases very slowly and may stall before reaching a good value.
```

## Convergence problems

| Problem | What happens | Fixes |
|---|---|---|
| Vanishing gradients | Gradients shrink through many layers; early layers stop learning | ReLU-family activations, batch or layer normalization, residual connections, good weight initialization |
| Exploding gradients | Gradients grow huge; weights become NaN | Gradient clipping, lower learning rate, normalization |
| Unscaled inputs | Features on very different scales slow or destabilize gradient descent | Standardize or normalize features |
| Dead neurons | ReLU units output zero for every input | Lower learning rate, leaky ReLU variants |

SageMaker Debugger has built-in rules that watch tensors during training (vanishing
gradients, exploding tensors, loss not decreasing, overfitting). Debugger stopped accepting new
customers on 30 July 2026; new projects log loss, gradient norms and learning rate to
CloudWatch, SageMaker AI managed MLflow or TensorBoard and alert on the same conditions. The
evaluation module returns to debugging.

```question
id: tr-q-loss-curves
prompt: Training loss keeps decreasing, but validation loss reached its minimum at epoch 12 and has risen since. Training is at epoch 30. What should the engineer do?
choices:
  - text: Use the model from around epoch 12 (early stopping on validation loss) and consider more regularization
    correct: true
  - text: Keep training, because the training loss is still falling
    why: Falling training loss with rising validation loss means the model is memorizing the training data.
  - text: Raise the learning rate
  - text: Remove the validation set to speed up training
explanation: The divergence between the curves is overfitting. Early stopping and checkpoints keep the best model; regularization delays the divergence.
```

```card
id: tr-c-epoch-step-batch
front: How are epochs, steps and batch size related?
back: Steps per epoch = training examples / batch size; total steps = epochs × steps per epoch. One step is one weight update on one batch.
```

```reflect
prompt: "A fine-tuning run of 3 epochs on 12,000 examples uses batch size 8 and learning rate 2e-4. The loss falls fast in the first epoch, then becomes noisy and climbs in epoch 3, while validation loss rises from the middle of epoch 2. What is happening and what would you change?"
answer: "There are 1,500 steps per epoch and 4,500 in total. The model starts overfitting in epoch 2 (validation loss rises) and the noisy, climbing training loss suggests the learning rate is too high late in training. Options: train 1–2 epochs with early stopping on validation loss, lower the learning rate or add a decay schedule, use a larger effective batch (gradient accumulation), and evaluate on a general set to catch forgetting."
```
