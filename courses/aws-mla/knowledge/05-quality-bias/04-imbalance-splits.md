---
title: Class imbalance and data splits
minutes: 25
objectives:
  - Choose between resampling, synthetic data, class weights and threshold tuning for an imbalanced target
  - Augment text and image data for minority classes
  - Split data into training, validation and test sets with stratification, time order or groups
  - Avoid leakage when resampling, deduplicating and cross-validating
key_points:
  - "With a rare positive class, accuracy is misleading; judge models by recall, precision, F1 and PR AUC"
  - "Fix imbalance in the training data only: oversample, undersample, SMOTE or class weights; validation and test keep the real distribution"
  - "XGBoost scale_pos_weight is about (negative count / positive count); many algorithms take class weights instead of resampling"
  - "Use stratified splits for rare classes, time-based splits for anything that is forecast, and group splits when one entity has many rows"
  - "k-fold cross-validation gives a more reliable estimate on small datasets; deduplicate before splitting"
pretest: [dq-smote, dq-stratified]
labs: [bias-imbalance]
---

Fraud, defects, churn and rare diseases share a problem: the interesting class is a small
fraction of the data. A model that always predicts "not fraud" can be 99.5% accurate and
completely useless.

## Recognize the problem

- Count the classes before anything else. A positive rate below about 10% deserves attention;
  below 1% it dominates the design.
- Switch the metric: **recall** (how many positives you catch), **precision** (how many alerts
  are real), **F1** and **PR AUC** reflect the minority class; accuracy does not.
- Decide what errors cost. A missed fraud and a blocked good customer rarely cost the same.

## Ways to fix it

| Technique | How it works | Watch out for |
|---|---|---|
| Random oversampling | Duplicate minority rows | Overfitting to the duplicated rows |
| Random undersampling | Drop majority rows | Throws away information; fine when data is plentiful |
| SMOTE | Create synthetic minority rows by interpolating between a minority row and its nearest minority neighbors | Numeric features; can blur class boundaries |
| Class weights | Make errors on the minority class cost more in the loss | No data duplication; supported by most algorithms |
| Threshold tuning | Keep the model, move the decision threshold | Needs well-calibrated scores and a validation set |
| Anomaly detection | Model "normal" only, flag what is unusual | Extremely rare or unlabeled positives |
| More data | Collect or label more positive examples | Usually the best fix, often the slowest |

On AWS, the common knobs are:

- **XGBoost** `scale_pos_weight`, typically set to *negative count / positive count*
  (for 1% positives, about 99), together with `eval_metric` set to `aucpr` or `auc`.
- **Linear Learner** `positive_example_weight_mult` (`balanced` computes it for you) and
  `binary_classifier_model_selection_criteria` such as `recall_at_target_precision`.
- **SageMaker Data Wrangler** has a *Balance data* transform with random oversampling,
  random undersampling and SMOTE.
- **Random Cut Forest** for unsupervised anomaly detection when labels are missing.

:::warning
Resample **after** splitting, and only the **training** set. Oversampling before the split
copies the same minority rows into both training and test sets, so the test score measures
memory, not generalization. Validation and test sets must keep the real class distribution.
:::

```question
id: dq-q-oversample-leak
prompt: A team oversamples the fraud class to 50% of the dataset, then splits it 80/20. The test recall is 0.97, but production recall is 0.55. What went wrong?
choices:
  - text: Oversampling before the split put copies of the same fraud rows in both sets, and the test set no longer had the real class distribution
    correct: true
  - text: Recall is not a valid metric for fraud
  - text: The test set was too large
  - text: SMOTE should have been used for the test set
    why: No resampling belongs in the test set.
explanation: Split first, resample only the training data, and evaluate on data with the real-world distribution.
```

### Text and image augmentation

When the minority class is text or images, create new, realistic variations instead of
copies:

- **Images:** flips, rotations, crops, scaling, brightness and color changes, noise. Only use
  transforms that keep the label true (a flipped "left arrow" sign is a "right arrow").
- **Text:** synonym replacement, back-translation (translate to another language and back,
  for example with Amazon Translate), paraphrasing with a foundation model on Amazon Bedrock,
  and templates. Review synthetic text: an LLM can drift off the label or repeat itself.
- Add augmented examples to the **training** set only, and keep track of which rows are
  synthetic.

## Splitting data

| Split | How | Use when |
|---|---|---|
| Random | Shuffle, then cut (for example 70/15/15 or 80/10/10) | Independent rows, balanced enough classes |
| Stratified | Keep the class ratio the same in every split | Rare classes; small datasets |
| Time-based | Train on the past, validate and test on later periods | Forecasting, or any model that will predict the future |
| Group-based | All rows of one entity go to the same split | Several rows per patient, customer, device or document |
| k-fold cross-validation | Train k times, each time holding out a different fold | Small datasets where one holdout split is too noisy |

```mermaid
gantt
  dateFormat YYYY-MM
  axisFormat %b %Y
  section Time-based split
  Train      :2025-01, 2025-10
  Validation :2025-10, 2025-12
  Test       :2025-12, 2026-02
```

- The **training** set fits the model, the **validation** set guides choices (hyperparameters,
  thresholds, early stopping) and the **test** set is touched once, at the end.
- **Deduplicate before splitting**, otherwise duplicates land on both sides.
- **Shuffle** before a random split (data often arrives sorted by date or class), but never
  shuffle time series across the split boundary.
- Fix a **random seed** and save the split, so experiments are reproducible and comparable.
- In SageMaker, you pass the splits as separate **train** and **validation** channels; Data
  Wrangler's *Split data* transform supports randomized, ordered, stratified and key-based
  splits; SageMaker Autopilot splits the data itself.

```question
id: dq-q-patient-split
prompt: A dataset has 50,000 scans from 4,000 patients, with several scans per patient. Validation accuracy is excellent, but accuracy on new patients is poor. Which split should have been used?
choices:
  - text: A group split by patient ID, so all scans of a patient are in the same split
    correct: true
  - text: A stratified split by diagnosis
    why: Stratification keeps class ratios but still mixes one patient's scans across splits.
  - text: A larger random validation set
  - text: A time-based split by scan date
explanation: When rows of one entity share traits, splitting them across sets lets the model recognize the entity instead of learning the task. Group splits measure performance on unseen entities.
```

```card
id: dq-c-smote
front: What does SMOTE do?
back: It creates synthetic minority-class rows by interpolating between a minority example and its nearest minority neighbors, applied to the training data only.
```

```card
id: dq-c-split-types
front: When do you use a time-based split and when a group split?
back: Time-based when the model predicts the future (train on the past, test on later periods); group split when one entity (patient, customer) has many rows, so it stays on one side.
```

:::tip
The **bias-imbalance** lab builds a stratified split, oversamples only the training set, and
checks that validation and test keep the original class ratio.
:::

```reflect
prompt: You predict which machines will fail in the next 7 days, from hourly sensor readings of 800 machines over two years. Failures are 0.3% of rows. Describe your split and how you would handle the imbalance.
answer: "Split by time (train on the first ~18 months, validate and test on later months), and make sure no machine's future readings leak into training windows; consider also holding out some machines entirely to test on unseen equipment. For imbalance, use class weights (scale_pos_weight around 330) or oversample failures in the training set only, evaluate with recall and PR AUC at a chosen alert rate, and tune the threshold on the validation period."
```
