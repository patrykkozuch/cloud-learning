---
title: SageMaker AI built-in algorithms
minutes: 30
objectives:
  - Match SageMaker AI built-in algorithms to supervised, unsupervised, text, time-series and vision problems
  - Know the input formats and instance types each family expects
  - Recognize the key hyperparameters of XGBoost, Linear Learner, K-Means, DeepAR and BlazingText
  - Decide between a built-in algorithm, script mode, JumpStart and AutoML
key_points:
  - "Tabular supervised: XGBoost, LightGBM, CatBoost, AutoGluon-Tabular, TabTransformer, Linear Learner, k-NN, Factorization Machines (sparse data)"
  - "Unsupervised: K-Means (clusters), PCA (dimensionality reduction), Random Cut Forest (anomalies), IP Insights (unusual IP usage); text: BlazingText, LDA and NTM (topics), Object2Vec"
  - "DeepAR forecasts many related time series with quantiles; vision: image classification, object detection, semantic segmentation"
  - "Many built-ins read CSV (label in the first column, no header) or RecordIO-protobuf; Factorization Machines need RecordIO-protobuf with float32 values; DeepAR reads JSON Lines"
  - "Built-in algorithms run from AWS-managed container images; hyperparameters are passed as strings in CreateTrainingJob"
pretest: [ap-xgboost-tabular, ap-rcf]
---

SageMaker AI ships optimized implementations of common algorithms as container images. You
point a training job at the image, your data in S3 and a set of hyperparameters; no training
code is needed. The exam expects you to pick the right one from a problem description.

## The catalog

| Problem | Built-in algorithm | Notes |
|---|---|---|
| Tabular classification or regression | **XGBoost** | The default first choice; CSV, LibSVM, Parquet or RecordIO-protobuf |
| | **LightGBM**, **CatBoost**, **AutoGluon-Tabular**, **TabTransformer** | Newer tabular options; CatBoost handles categorical features natively, AutoGluon ensembles many models |
| | **Linear Learner** | Linear and logistic regression, multiclass; normalizes data and trains several models in parallel |
| | **k-NN** | Classification or regression by nearest neighbors, with an index (Faiss) |
| | **Factorization Machines** | Very sparse, high-dimensional data such as click prediction |
| Time series | **DeepAR** | One model across many related series; probabilistic (quantile) forecasts; handles cold starts |
| Clustering | **K-Means** | You set `k`; scale features first |
| Dimensionality reduction | **PCA** | `regular` mode for moderate data, `randomized` for many rows and features |
| Anomaly detection | **Random Cut Forest** | Anomaly score per record; no labels needed |
| | **IP Insights** | Learns which entities (users, accounts) normally use which IP addresses |
| Text | **BlazingText** | Word2Vec embeddings or fast supervised text classification |
| | **LDA**, **Neural Topic Model** | Unsupervised topics in a document collection |
| | **Object2Vec** | Embeddings for pairs (sentence pairs, user-item pairs) |
| | **Sequence-to-Sequence** | Translation and summarization (today usually done with FMs) |
| Vision | **Image Classification** | One label per image; transfer learning from pre-trained weights |
| | **Object Detection** | Boxes and classes for each object |
| | **Semantic Segmentation** | A class for every pixel |

:::exam
Map the clue to the algorithm: "sparse" and "click" to Factorization Machines; "anomaly"
without labels to Random Cut Forest; "IP address" to IP Insights; "many related time series"
to DeepAR; "topics" to LDA or NTM; "word embeddings" or "fast text classification" to
BlazingText; "tabular" to XGBoost (or LightGBM, CatBoost).
:::

## Input formats and instances

- **CSV**: the target in the **first column**, **no header row**. For unsupervised algorithms,
  there is no label column.
- **RecordIO-protobuf**: a binary format that SageMaker AI streams efficiently, especially in
  Pipe or FastFile mode. **Factorization Machines** train only on RecordIO-protobuf with
  `float32` values; Linear Learner, k-NN, K-Means, PCA and RCF accept it as well as CSV.
- **JSON Lines** for **DeepAR**, one series per line:

```json
{"start": "2026-01-05 00:00:00", "target": [12, 15, 9, 22], "cat": [3], "dynamic_feat": [[0, 1, 0, 0]]}
```

- **Text files** for **BlazingText**: one sentence per line; in supervised mode each line
  starts with `__label__<class>`.
- **Images** (JPEG, PNG) with a list file or an augmented manifest, or RecordIO, for the vision
  algorithms.

| Family | Instances |
|---|---|
| XGBoost | CPU (memory-bound, choose enough RAM); GPU supported for large data |
| Linear Learner, k-NN, PCA | CPU or GPU |
| Random Cut Forest, LDA | CPU only |
| DeepAR | CPU or GPU for training; CPU for inference |
| Vision algorithms, Seq2Seq | GPU for training |

```question
id: ap-q-fm-format
prompt: A training job for the Factorization Machines built-in algorithm fails while reading a CSV file of one-hot encoded features. What should the engineer change?
choices:
  - text: Convert the data to RecordIO-protobuf with float32 values
    correct: true
  - text: Add a header row to the CSV file
    why: Built-in algorithms expect CSV without a header, and Factorization Machines don't train on CSV at all.
  - text: Switch to a GPU instance
  - text: Gzip the CSV file
explanation: Factorization Machines are built for sparse data and train on RecordIO-protobuf with float32 tensors.
```

## Key hyperparameters

| Algorithm | Hyperparameters to know |
|---|---|
| XGBoost | `num_round` (trees), `eta` (learning rate), `max_depth`, `subsample`, `colsample_bytree`, `min_child_weight`, `gamma`, `alpha`/`lambda` (L1/L2), `objective` (`binary:logistic`, `multi:softprob`, `reg:squarederror`), `num_class`, `eval_metric`, `scale_pos_weight`, `early_stopping_rounds` |
| Linear Learner | `predictor_type` (`binary_classifier`, `multiclass_classifier`, `regressor`), `num_classes`, `l1`, `wd` (L2), `learning_rate`, `mini_batch_size`, `normalize_data`, `num_models`, `positive_example_weight_mult`, `binary_classifier_model_selection_criteria` |
| K-Means | `k`, `feature_dim`, `init_method` (`random` or `kmeans++`), `extra_center_factor` |
| Random Cut Forest | `num_trees`, `num_samples_per_tree`, `feature_dim` |
| DeepAR | `prediction_length`, `context_length`, `time_freq`, `likelihood`, `epochs`, `num_cells`, `num_layers` |
| BlazingText | `mode` (`cbow`, `skipgram`, `batch_skipgram` or `supervised`), `vector_dim`, `window_size`, `word_ngrams` |

The training job passes hyperparameters as **strings**:

```python
import boto3

sm = boto3.client("sagemaker")
sm.create_training_job(
    TrainingJobName="churn-xgb-2026-12-01",
    AlgorithmSpecification={
        # The XGBoost image for your Region; Terraform's aws_sagemaker_prebuilt_ecr_image
        # data source and the SageMaker Python SDK can look it up.
        "TrainingImage": "<account>.dkr.ecr.<region>.amazonaws.com/sagemaker-xgboost:1.7-1",
        "TrainingInputMode": "File",
    },
    HyperParameters={
        "objective": "binary:logistic",
        "num_round": "300",
        "eta": "0.1",
        "max_depth": "6",
        "eval_metric": "auc",
        "early_stopping_rounds": "20",
    },
    InputDataConfig=[
        {"ChannelName": "train", "ContentType": "text/csv",
         "DataSource": {"S3DataSource": {"S3DataType": "S3Prefix",
                                         "S3Uri": "s3://ml-data/churn/train/"}}},
        {"ChannelName": "validation", "ContentType": "text/csv",
         "DataSource": {"S3DataSource": {"S3DataType": "S3Prefix",
                                         "S3Uri": "s3://ml-data/churn/validation/"}}},
    ],
    OutputDataConfig={"S3OutputPath": "s3://ml-models/churn/"},
    ResourceConfig={"InstanceType": "ml.m5.2xlarge", "InstanceCount": 1, "VolumeSizeInGB": 30},
    RoleArn="arn:aws:iam::111122223333:role/SageMakerTrainingRole",
    StoppingCondition={"MaxRuntimeInSeconds": 3600},
)
```

```question
id: ap-q-rcf-threshold
prompt: A Random Cut Forest model returns an anomaly score for each record. How is a record usually flagged as anomalous?
choices:
  - text: Its score is far above the typical scores, for example more than three standard deviations above the mean score
    correct: true
  - text: Its score is exactly 1.0
    why: RCF scores are not probabilities and have no fixed maximum.
  - text: The model returns the label "anomaly"
    why: RCF returns scores, not labels; you choose the threshold.
  - text: Its score is below zero
explanation: RCF is unsupervised; the threshold on its scores is a business choice, and a few standard deviations above the mean is a common starting point.
```

## Built-in, script mode, JumpStart or AutoML?

| Option | Choose it when |
|---|---|
| Built-in algorithm | A built-in fits the problem; you want no training code and optimized, scalable implementations |
| Script mode (framework containers for scikit-learn, PyTorch, TensorFlow, Hugging Face, XGBoost) | You need your own model code or preprocessing, but not your own container |
| Your own container | Unusual dependencies or languages; you build an image that follows the SageMaker AI container contract |
| SageMaker JumpStart | You want a pre-trained model (vision, text, foundation models) to deploy or fine-tune |
| AutoML (SageMaker Autopilot, or Canvas for no code) | You want SageMaker AI to try algorithms and hyperparameters for tabular, text, image or time-series data and explain the best model |

```card
id: ap-c-xgboost-hyperparameters
front: Which XGBoost hyperparameters control overfitting?
back: max_depth and min_child_weight (tree complexity), eta with num_round (learning rate and trees), subsample and colsample_bytree (randomness), gamma, alpha and lambda (regularization), and early_stopping_rounds.
```

```card
id: ap-c-builtin-formats
front: What input format do built-in algorithms expect for CSV training data?
back: The label in the first column and no header row (no label column for unsupervised algorithms). Factorization Machines need RecordIO-protobuf with float32 instead.
```

```reflect
prompt: "Choose a built-in algorithm for each case and name one hyperparameter you'd set first: (1) 4,000 store-level sales series to forecast 12 weeks ahead; (2) spotting unusual logins by user and IP; (3) 2 million labeled support tickets in 30 classes; (4) a 300-column tabular credit dataset."
answer: "(1) DeepAR, prediction_length = 12 (with time_freq W). (2) IP Insights (vector_dim, num_entity_vectors), or Random Cut Forest on engineered login features. (3) BlazingText in supervised mode (word_ngrams = 2 to capture short phrases). (4) XGBoost (max_depth and eta with early stopping), with SHAP for explanations if decisions must be justified."
```
