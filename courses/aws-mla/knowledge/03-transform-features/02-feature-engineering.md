---
title: Feature engineering and encoding
minutes: 30
objectives:
  - Scale numeric features with normalization, standardization or robust scaling, and know which algorithms need it
  - Apply log transforms, binning, feature splitting, interactions and cyclical encoding
  - Encode categorical features with one-hot, ordinal, target and hash encodings
  - Turn text into features with tokenization, n-grams and TF-IDF, and reduce dimensions with PCA and feature selection
key_points:
  - "Normalization (min-max) maps to [0, 1]; standardization gives mean 0 and standard deviation 1; robust scaling uses the median and IQR"
  - "Distance- and gradient-based models (KNN, k-means, SVM, linear models, neural networks, PCA) need scaling; tree-based models do not"
  - "Log transforms tame long right tails; binning lets linear models learn non-linear effects; sine and cosine encode cyclical values such as hour of day"
  - "One-hot for few nominal categories, ordinal for ordered categories, target encoding or hashing for high cardinality (target encoding out of fold to avoid leakage)"
  - "TF-IDF weights words by how specific they are to a document; PCA turns many correlated features into fewer uncorrelated components"
pretest: [fe-standardize-knn, fe-one-hot]
labs: [clean-and-engineer]
---

A model can only learn from what its features express. Feature engineering turns raw columns
into representations that make the patterns easy to learn: the right scale, the right shape,
categories as numbers, timestamps as calendar facts, text as weighted terms.

## Scaling numeric features

| Technique | Formula | Result | Use when |
|---|---|---|---|
| **Normalization** (min-max) | (x − min) / (max − min) | Range [0, 1] | Bounded inputs, such as pixel values or neural network inputs |
| **Standardization** (z-score) | (x − mean) / std | Mean 0, standard deviation 1 | Most numeric features for linear models, SVMs, neural networks |
| **Robust scaling** | (x − median) / IQR | Centered, outliers matter less | Features with outliers |

Scaling matters for algorithms that compare magnitudes across features:

- **Distance-based:** k-nearest neighbors, k-means, SVMs with RBF kernels. Without scaling, the
  feature with the largest range dominates every distance.
- **Gradient-based:** linear and logistic regression (especially with regularization), neural
  networks. Unscaled features slow or destabilize gradient descent and make penalties unfair.
- **Variance-based:** PCA, which would otherwise chase the feature with the largest units.

**Tree-based models** (decision trees, random forests, XGBoost, LightGBM) split on one feature
at a time and do not need scaling.

```question
id: fe-q-scaler-choice
prompt: A feature has most values between 0 and 50 but a few legitimate values above 10,000. You will train a logistic regression. Which scaler is most robust?
choices:
  - text: Robust scaling with the median and interquartile range
    correct: true
  - text: Min-max normalization
    why: The extreme values define the max, squeezing almost all other values near 0.
  - text: No scaling, because logistic regression ignores scale
    why: Scale affects gradient descent and regularization in logistic regression.
  - text: One-hot encoding
explanation: Robust scaling centers on the median and divides by the IQR, so a few extreme values barely change how the bulk of the data is scaled. A log transform first is another good option.
```

## Changing the shape of a feature

- **Log transform**, `log(1 + x)`: compresses long right tails (amounts, counts, durations) so the
  distribution is closer to symmetric and relationships closer to linear. Box-Cox and Yeo-Johnson
  transforms generalize the idea.
- **Binning** (discretization): turns a number into ranges. Equal-width bins split the range
  evenly; equal-frequency (quantile) bins hold the same number of rows each; domain bins follow
  business rules (age bands, credit tiers). Binning lets a linear model learn a different effect
  per range and reduces the influence of noise and outliers.
- **Feature splitting:** extract parts that carry meaning. A timestamp becomes hour, day of week,
  month and "is holiday"; an email address becomes its domain; "Seattle, WA" becomes city and
  state; a product code "EU-SHOE-0042" becomes region and category.
- **Interactions and ratios:** combine features when their relationship matters more than either
  alone: price per square meter, debt-to-income ratio, clicks per session.
- **Cyclical encoding:** hour 23 and hour 0 are neighbors, but as numbers they are 23 apart.
  Encode with `sin(2π·hour/24)` and `cos(2π·hour/24)` so that the model sees the circle.

```python
import numpy as np

df["amount_log"] = np.log1p(df["amount"])
df["age_band"] = pd.cut(df["age"], bins=[0, 25, 40, 55, 70, 120], labels=False)
df["hour_sin"] = np.sin(2 * np.pi * df["ts"].dt.hour / 24)
df["hour_cos"] = np.cos(2 * np.pi * df["ts"].dt.hour / 24)
df["day_of_week"] = df["ts"].dt.dayofweek
df["price_per_m2"] = df["price"] / df["area_m2"]
```

## Encoding categorical features

| Encoding | How | Use for | Watch out for |
|---|---|---|---|
| **One-hot** | One binary column per category | Nominal categories with few values | Column explosion with high cardinality; unseen categories at inference |
| **Ordinal (label)** | Map categories to integers | Ordered categories (sizes, levels); tree models | Implies an order that nominal categories don't have |
| **Target (mean)** | Replace with the mean label for that category | High-cardinality categories | Leaks the label unless computed out of fold, with smoothing |
| **Frequency** | Replace with how often the category appears | High cardinality, when frequency is informative | Different categories can collide |
| **Hashing** | Hash into a fixed number of buckets | Very high or open-ended cardinality | Collisions; not reversible |
| **Learned embeddings** | Dense vectors trained by a neural network | Very high cardinality (users, products) | Needs a neural model and enough data |

Plan for **categories you have never seen**: map them to an "other" bucket, or use an encoder
configured to ignore unknown values, so that a new product code does not crash the endpoint.

```card
id: fe-c-encoding-choice
front: Which categorical encoding suits nominal, ordered and high-cardinality features?
back: One-hot for few nominal categories, ordinal for ordered categories, target encoding (out of fold) or hashing for high cardinality.
```

## Text features for classic models

Classic models need text as numbers:

1. **Clean and normalize:** lowercase, strip markup, unify whitespace, optionally remove stop
   words.
2. **Tokenize:** split into words or sub-words; **n-grams** keep short phrases ("not good").
3. **Stem or lemmatize:** reduce "running" and "ran" to "run" when the vocabulary is sparse.
4. **Vectorize:** **bag of words** counts terms; **TF-IDF** weights each term by how often it
   appears in this document and how rare it is across documents, so words that appear everywhere
   count for little.

Modern NLP replaces most of this with **embeddings** from pre-trained models, which capture
meaning rather than exact words. The generative AI data module covers embeddings, tokenization
for language models and text augmentation.

## Fewer, better features

More features are not always better: they slow training, add noise and increase the risk of
overfitting.

- **Feature selection** keeps the most useful features: drop near-constant and highly
  correlated duplicates, rank by mutual information or model importance, or let L1
  regularization zero out weak features.
- **Principal component analysis (PCA)** projects many correlated features onto a few
  uncorrelated components ordered by explained variance. You lose direct interpretability of
  each feature. SageMaker AI has a built-in PCA algorithm for large datasets.

```question
id: fe-q-unseen-category
prompt: An endpoint fails when a request contains a product category added after the model was trained. The model uses one-hot encoding. What is the most robust fix?
choices:
  - text: Configure the encoder to map unknown categories to an "other" bucket or to all zeros, and retrain periodically to learn new categories
    correct: true
  - text: Reject every request with an unknown category
    why: That turns a predictable situation into an outage.
  - text: Switch to min-max scaling
  - text: Remove the category feature from the model
    why: That loses a useful feature to fix an encoding problem.
explanation: Production data always contains surprises. Encoders must handle unseen values gracefully, and monitoring should show when they become frequent.
```

```reflect
prompt: "For a model that predicts a house's sale price, describe how you would engineer features from these raw columns, and why: sale timestamp, area in square meters, year built, postal code (30,000 values) and number of rooms."
answer: "From the timestamp: month and day of week (month encoded cyclically) and year, to capture seasonality and market trends. Area: a log transform if it is skewed. Year built: turn it into age at sale (sale year minus year built), a feature split that is more meaningful than the raw year. Postal code: target encoding computed out of fold, or hashing, because one-hot would create 30,000 columns; or join external facts per postal code. Rooms: keep numeric, cap impossible values, and consider area per room as an interaction. Scale the numeric features if the model is linear or a neural network; skip scaling for tree models."
```
