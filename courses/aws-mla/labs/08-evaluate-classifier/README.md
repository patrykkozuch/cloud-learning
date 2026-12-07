# Evaluate a classifier and choose its threshold

A payments team trained fraud model **v3**. It has scored two held-out sets, in
`predictions/validation.csv` and `predictions/test.csv`: one row per transaction with the true
label (1 is fraud) and the model's score. Before anyone deploys it, you need answers the
business understands: how many frauds does it catch, how many good customers does it bother, and
**where should the threshold be**? A missed fraud costs about 400 EUR; blocking and reviewing a
legitimate payment costs about 5 EUR.

```mermaid
flowchart LR
  V[validation scores] --> T[choose_threshold<br/>lowest expected cost] --> E
  X[test scores] --> E[confusion matrix<br/>and metrics at that threshold]
  E --> R[(S3 evaluation.json)]
  E --> C[CloudWatch metrics<br/>ModelVersion=v3]
```

Complete the **TODOs** in `evaluate.py`:

1. **`confusion_matrix`** - TP, FP, TN and FN at a threshold.
2. **`classification_metrics`** - precision, recall, specificity and F1.
3. **`roc_auc`** - the share of (fraud, legitimate) pairs the model ranks correctly.
4. **`choose_threshold`** and **`main`** - the threshold with the lowest expected cost, chosen
   on **validation** data; the test set is only used for the final report.
5. **`publish_metrics`** - CloudWatch custom metrics with a `ModelVersion` dimension.

Click **Evaluate** and read the output. Then compare with a model that never flags anything:
its accuracy is 98%, higher than the cost-optimal threshold's, and it lets every fraud through.
With rare positives, **accuracy hides what matters**: look at recall, precision and the cost.

:::note What the emulator does and doesn't do
S3 and CloudWatch behave as in AWS. In a SageMaker AI pipeline, this script would run as a
processing step after training, and a condition step (or a Step Functions Choice state, as in
the stacks-quality-gate lab) would read `evaluation.json` to decide whether to register the
model. The model's scores are pre-computed here because the emulator can't host the model.
:::

:::tip Exam angle
"Catch as many frauds as possible" means recall; "each alert costs an investigator's time"
means precision. ROC AUC doesn't depend on the threshold; with rare positives, PR AUC shows
differences ROC AUC hides. Choose thresholds on validation data and report on test data.
:::

**Explore:** what threshold would you pick if the business demanded a recall of at least 0.95?
Pick the **highest** threshold that still meets it, and compare its expected cost.
