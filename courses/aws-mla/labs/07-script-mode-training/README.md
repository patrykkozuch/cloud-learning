# A script-mode training job, ready for Spot

The churn team trains a logistic regression nightly. Their script works on a laptop, but
SageMaker AI can't run it: it reads hard-coded folders, prints chatty logs nobody can chart,
always trains for every epoch and starts from zero when anything interrupts it. Your job is to
make `train.py` follow the **script-mode contract**, then write the `CreateTrainingJob` request
that runs it on **managed Spot** capacity, for up to 90% less than On-Demand.

```mermaid
flowchart LR
  S3[(S3 channels<br/>train/, validation/)] -->|/opt/ml/input/data/&lt;channel&gt;<br/>SM_CHANNEL_*| T[train.py in the<br/>scikit-learn container]
  HP[HyperParameters] -->|--epochs 100 ...| T
  T -->|stdout| CW[CloudWatch Logs<br/>metric definitions]
  T <-->|/opt/ml/checkpoints| CK[(S3 checkpoints)]
  T -->|SM_MODEL_DIR| M[(model.tar.gz)]
```

Complete the **TODOs**:

1. **`train.py`, `parse_args`** - default the channel and model directories to `SM_CHANNEL_TRAIN`,
   `SM_CHANNEL_VALIDATION` and `SM_MODEL_DIR`, falling back to the local folders.
2. **`train.py`, the epoch loop** - print one line per epoch:
   `epoch=3 train:loss=0.4486 validation:loss=0.4283 validation:auc=0.8290`.
3. **`train.py`, early stopping** - keep the weights with the lowest validation loss and stop
   after `--patience` epochs without improvement.
4. **`train.py`, checkpoints** - save the state after every epoch and resume from it.
5. **`training_job.json`** - the request still has four problems:
   1. hyperparameter values must be **strings**;
   2. add a **`validation` channel**: each channel name becomes an `SM_CHANNEL_<NAME>` variable;
   3. add **metric definitions** for `validation:auc` and `validation:loss`, each a regex with one
      capture group;
   4. turn on **managed Spot training**: `EnableManagedSpotTraining`, a `MaxWaitTimeInSeconds`
      at least as long as `MaxRuntimeInSeconds`, and a `CheckpointConfig` whose S3 URI receives
      `/opt/ml/checkpoints`.

**Train locally** runs the script with the same variables the container sets. **Simulate a Spot
interruption** trains five epochs, then starts the job again as SageMaker would after Spot
capacity is reclaimed: with TODO 4 done, the second run resumes at epoch 5 instead of epoch 0.

:::note What the emulator does and doesn't do
The emulator can't run SageMaker AI training jobs, so the checks run `train.py` in a copy of the
container's directory layout, with the same environment variables and arguments, and validate
`training_job.json` against the CreateTrainingJob API model from the AWS SDK (botocore), the
same validation the SDK applies before it sends a request. In AWS, the SageMaker Python SDK's
`ModelTrainer` builds this request for you; writing it by hand shows what each field does. The
image URI is the scikit-learn framework image for us-east-1; look up the current one for your
Region and version in the SageMaker AI documentation.
:::

:::tip Exam angle
Managed Spot training needs `MaxWaitTimeInSeconds` ≥ `MaxRuntimeInSeconds` and checkpoints, or an
interruption restarts training from the beginning. Metrics reach CloudWatch only through metric
definitions (regexes over the logs); built-in algorithms define theirs for you. Early stopping and
checkpoints also matter for automatic model tuning.
:::

**Explore:** compare the best epoch with `--learning-rate 0.01` and `0.2`. Which one stops earlier,
and which ends with the better validation AUC?
