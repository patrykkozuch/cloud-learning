---
title: Cleaning data
minutes: 25
objectives:
  - Choose a strategy for missing values based on why and how much data is missing
  - Detect outliers with statistics and domain rules, and decide whether to remove, cap, transform or keep them
  - Remove exact and near duplicates, and fix inconsistent values
  - Avoid data leakage while cleaning
key_points:
  - "Missing values: drop only when few rows are affected at random; otherwise impute (median for skewed numbers, mode for categories, model-based when relationships matter) and consider a missing-indicator feature"
  - "Outliers: check against domain knowledge first; errors are removed or set to missing, genuine extremes may be capped (winsorized), transformed or kept"
  - "Detect outliers with z-scores, the 1.5 × IQR rule, domain rules or anomaly detection such as Random Cut Forest"
  - "Deduplicate before splitting, or copies of training rows end up in the test set; AWS Glue FindMatches finds fuzzy duplicates"
  - "Fit every cleaning statistic (medians, caps, encoders) on the training data only, then reuse it for validation, test and production"
pretest: [fe-impute-median, fe-outlier-iqr]
labs: [clean-and-engineer]
---

Real data is messy: fields are blank, sensors glitch, systems disagree on spellings and the same
customer appears three times. Models trained on messy data learn the mess. Cleaning is where
most data preparation time goes, and the exam expects you to pick a sensible treatment for each
problem and to avoid the classic trap: **leakage**.

## Missing values

Start by asking *why* values are missing:

- **Missing completely at random:** a sensor occasionally drops a reading. Dropping or simple
  imputation is fine.
- **Missing at random**, depending on other observed features: older app versions never
  sent the field. Model-based imputation can use the other features.
- **Missing not at random:** high earners skip the income question. The fact that a value is
  missing carries information: keep it as a feature.

| Strategy | When to use | Notes |
|---|---|---|
| Drop rows | Few rows affected, missing at random, plenty of data | Shrinks the dataset; can introduce bias if missingness is not random |
| Drop the column | Most values missing and the feature is weak | Check importance first |
| Mean imputation | Roughly symmetric numeric features | Sensitive to outliers |
| Median imputation | Skewed numeric features (income, amounts) | Robust to outliers |
| Mode or "unknown" category | Categorical features | "Unknown" keeps the information that it was missing |
| Model-based (KNN, iterative regression) | Values predictable from other features | More accurate, more compute, must be fitted on training data |
| Forward or backward fill, interpolation | Time series | Never fill backwards across the prediction point: that is future data |
| Missing indicator | Missingness may itself be predictive | Add `x_missing = 1` next to the imputed `x` |

```python
import pandas as pd

train = pd.read_parquet("train.parquet")
medians = train[["income", "tenure_months"]].median()        # fitted on training data only

def impute(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col, value in medians.items():
        df[f"{col}_missing"] = df[col].isna().astype(int)
        df[col] = df[col].fillna(value)
    df["plan"] = df["plan"].fillna("unknown")
    return df
```

```question
id: fe-q-missing-strategy
prompt: Only 0.3% of rows in a 2-million-row dataset have a missing value, scattered at random across columns. What is the simplest acceptable treatment?
choices:
  - text: Drop the rows with missing values
    correct: true
  - text: Build a model to predict each missing value
    why: Possible, but far more effort than 0.3% of rows justifies.
  - text: Fill every missing value with 0
    why: Zero is a real value for many features and would distort them.
  - text: Drop every column that has a missing value
    why: That would throw away whole features for a handful of rows.
explanation: When few rows are affected and the values are missing at random, dropping them loses little information and adds no bias.
```

## Outliers

An outlier is a value far from the rest. It may be an **error** (a temperature of 9,999 °C, an
age of 212, a negative quantity) or a **genuine extreme** (a whale customer, a real fraud).

Detect them with:

- **Domain rules:** physically or logically impossible values. The most reliable test.
- **Z-score:** values more than about 3 standard deviations from the mean. Works for roughly
  normal distributions.
- **Interquartile range:** values below Q1 − 1.5 × IQR or above Q3 + 1.5 × IQR. Robust to skew.
- **Anomaly detection models,** such as the SageMaker AI Random Cut Forest algorithm or an
  isolation forest, for multivariate outliers that look normal one feature at a time.

Then decide:

| Treatment | When |
|---|---|
| Remove, or set to missing and impute | Errors |
| Cap (winsorize) at a percentile, such as the 1st and 99th | Genuine but extreme values that would dominate a scale-sensitive model |
| Transform (log, square root) | Long-tailed but meaningful distributions |
| Keep | Extremes are what you are predicting (fraud, failures), or the model is robust (trees) |

:::warning Don't clean away the signal
In fraud detection, predictive maintenance and anomaly detection, the "outliers" are often the
positive class. Removing them because they look unusual deletes exactly what the model must
learn.
:::

```question
id: fe-q-iqr
prompt: For a feature, Q1 is 20 and Q3 is 40. Using the 1.5 × IQR rule, which values count as outliers?
choices:
  - text: Values below −10 or above 70
    correct: true
  - text: Values below 20 or above 40
    why: That is just the interquartile range itself; half of all values lie outside it.
  - text: Values below 10 or above 50
  - text: Values more than 3 standard deviations from the mean
    why: That is the z-score rule, not the IQR rule.
explanation: IQR = 40 − 20 = 20. The fences are 20 − 1.5 × 20 = −10 and 40 + 1.5 × 20 = 70.
```

## Duplicates

**Exact duplicates** come from retries, double loads or joins that multiply rows. **Near
duplicates** come from typos and formatting: "ACME Corp." and "Acme Corporation", or the same
address with different abbreviations.

- Remove exact duplicates with `DISTINCT`, `drop_duplicates()` or a window over a business key.
- Normalize before comparing: case, whitespace, punctuation, units, date formats.
- For fuzzy duplicates at scale, the **AWS Glue FindMatches** ML transform learns from pairs you
  label as match or no-match.
- **Deduplicate before splitting** into training and test sets. Otherwise the same example sits
  on both sides and evaluation overstates performance.

## Inconsistent and invalid values

Other common fixes: unify units (pounds and kilograms), currencies and time zones; map spelling
variants of categories ("NY", "New York", "new york") to one value; parse dates in one format;
enforce types and ranges with validation rules. The data quality lesson shows how to turn these
rules into automatic checks with AWS Glue Data Quality and DataBrew.

## Leakage: the trap in every step

**Data leakage** is when information that won't be available at prediction time, or that
comes from the evaluation data, gets into training. It makes offline metrics look great and
production results disappointing. Cleaning is a common source:

- Imputing with a median computed on the *whole* dataset, test set included.
- Capping at percentiles of the whole dataset.
- Filling time series backwards, from future values.
- Deduplicating after the split.

The rule: **split first** (after deduplication), **fit every statistic on the training split**,
save it with the model, and apply it unchanged to validation, test and production data.

```card
id: fe-c-leakage
front: What is data leakage?
back: Information in training that will not be available at prediction time or that comes from evaluation data, which makes offline metrics better than production performance.
```

```card
id: fe-c-iqr-rule
front: What is the 1.5 × IQR outlier rule?
back: Values below Q1 − 1.5 × IQR or above Q3 + 1.5 × IQR, where IQR = Q3 − Q1, are flagged as outliers.
```

```reflect
prompt: A teammate computes the median of each column on the full dataset, fills missing values with it, then splits into training and test sets. Explain what is wrong and how to fix it.
answer: The medians include the test rows, so information from the test set flows into the training data and the test score is slightly optimistic. Split first, compute the medians on the training split only, apply those same values to the test split and to production data, and save them with the model so serving uses identical preprocessing.
```
