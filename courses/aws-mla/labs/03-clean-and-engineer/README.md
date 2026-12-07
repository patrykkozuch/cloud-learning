# Clean data and engineer features

A subscription company wants to predict which customers will cancel. The CRM export in
`customers.csv` is what real data looks like: regions spelled four ways, blank ages and
spends, ages of 0 and 999, a few customers who spend thousands a month, and customers exported
twice. Your job is `prepare.py`: turn the export into training data for a SageMaker AI built-in
algorithm, without leaking validation data into the preprocessing.

```mermaid
flowchart LR
  R[customers.csv] --> C[clean<br/>spellings, ages, duplicates] --> S[split<br/>80 / 20 by customer]
  S -->|training rows| F[fit<br/>medians, cap, scaling]
  F --> T[transform<br/>both splits]
  S -->|validation rows| T
  T --> O[(S3: train/ and validation/<br/>CSV, label first)]
  F --> J[(S3: preprocessing.json)]
```

The features `transform()` produces:

| Feature | From | How |
| --- | --- | --- |
| `age`, `age_missing` | age | Impute with the training median, and flag that it was missing |
| `spend_log_z` | monthly_spend | Impute with the median, cap at the 1.5 × IQR fence, `log1p`, standardize |
| `tenure_z` | tenure_months | Standardize with the training mean and standard deviation |
| `plan` | plan | Ordinal: basic 0, standard 1, premium 2 |
| `hour_sin`, `hour_cos` | signup_hour | Cyclical, so 23:00 sits next to 00:00 |
| `region_east` … | region | One-hot for regions seen in training; an unseen region is all zeros |

Complete the **TODOs** in `prepare.py`:

1. **`clean`** - strip and lower-case region and plan, treat an age outside 18-100 as missing,
   and keep only the first row of each customer. Deduplicating **before** the split keeps copies
   of training customers out of validation.
2. **`main`** - fit the statistics on the **training split only**.
3. **`fit`** - compute the spend cap (the 1.5 × IQR upper fence) and the mean and standard
   deviation of `log1p(spend)` after imputing and capping, exactly as `transform()` will.
4. **`transform`** - impute, cap, log-transform and standardize the spend, and set the
   missing-age flag.
5. **`to_csv`** - built-in algorithms such as XGBoost and Linear Learner read CSV with the
   **label in the first column** and **no header**.
6. **`upload`** - one S3 prefix per **channel** (`train/`, `validation/`), plus
   `preprocessing.json`, so the inference code can apply exactly the same statistics.

Click **Run preparation**, then **Run checks**. Until TODO 1 is done, the run stops with a
`KeyError` on a plan spelled `'PREMIUM '`: that's the mess TODO 1 cleans up. The first four
checks test your functions directly, so you can work through them one at a time.

:::note What the emulator does and doesn't do
Only S3 is involved, and it behaves as in AWS. At scale you would run the same logic as a
SageMaker Processing job (scikit-learn or Spark), a Glue job or a Data Wrangler flow, and keep
features in Feature Store. The lab uses only the Python standard library so you can see every
step; scikit-learn's `SimpleImputer`, `StandardScaler` and `OneHotEncoder(handle_unknown="ignore")`
do the same work with the same fit-on-training rule.
:::

:::tip Exam angle
Questions about suspiciously good validation scores usually hide **leakage**: statistics fitted
on all the data, duplicates across splits, or features that only exist after the outcome. Tree
models such as XGBoost don't need scaling; linear models and neural networks do.
:::

**Explore:** compare `age_median` in `preprocessing.json` with the median of all rows, and
count the rows whose `spend_log_z` sits at the cap.
