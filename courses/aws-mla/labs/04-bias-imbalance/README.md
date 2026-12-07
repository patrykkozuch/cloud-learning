# Measure bias and fix class imbalance

A lender wants a model that pre-screens loan applications. Before anyone trains it, the
responsible AI review asks two questions about `applications.csv`:

1. **Is the historical data biased against women?** Measure it with the pre-training metrics
   that SageMaker Clarify reports, using `gender` as the facet (women are facet *d*) and
   `approved` as the label.
2. **Only 20% of applications were approved.** Build train, validation and test sets that a
   model can learn from without lying to you about its performance.

Complete the **TODOs** in `analyze.py`:

1. **`bias_metrics`** - class imbalance, CI = (n_a − n_d) / (n_a + n_d), and difference in
   proportions of labels, DPL = q_a − q_d.
2. **`demographic_disparity` and `cdd`** - DD compares facet d's share of rejections with its share
   of approvals; CDD averages DD inside each loan product, weighted by the product's size.
3. **`stratified_split`** - 70 / 15 / 15, keeping the approval rate in every split.
4. **`oversample` and `scale_pos_weight`** - balance the classes with copies of approved rows,
   and compute the class-weight alternative, negatives / positives.
5. **`main`** - split first, then compute the weight and oversample **only the training split**.

Click **Run analysis** and read the report before you run the checks. DPL says women were
approved about 11 points less often than men. Demographic disparity over all applications (DD)
is about 0.15, but CDD, which only compares people who applied for the same product, is about
half of that. Part of the gap comes from **which products** women applied for: most applied for
personal loans, which are approved least often for everyone (Simpson's paradox at work). The rest
of the gap remains inside the products and needs a closer look, starting with personal loans.

:::note What the emulator does and doesn't do
Clarify runs as a SageMaker processing job, which the emulator can't run, and it stopped
accepting new customers in July 2026. AWS now recommends computing the same metrics with your own
code (pandas or scikit-learn) for new projects, which is what you do here; the formulas match
Clarify's. The report and splits go to S3, which behaves as in AWS.
:::

:::tip Exam angle
CI and DPL are easy to compute from counts, so expect a question that gives you counts. Resample
**after** splitting and only the **training** data; validation and test keep the real class mix.
Class weights such as XGBoost's `scale_pos_weight` are the alternative that doesn't duplicate rows.
:::

**Explore:** compute DD for each product on its own (filter the rows, then call
`demographic_disparity`). Which product holds most of the remaining disparity?
