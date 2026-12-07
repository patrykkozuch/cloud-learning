# A secure, cataloged data lake

Your team stores card transactions for a fraud model in **`ml-data-lake`**. Before anyone trains
on it, the bucket must meet the security baseline, keep costs down as data ages, be queryable
through the Glue Data Catalog, and carry data quality rules for the daily extract.

`main.tf` has the structure. Complete the **TODOs**:

1. **Versioning** on, so a bad overwrite of training data can be undone.
2. **Encryption** with the customer managed key `alias/ml-data-lake` (SSE-KMS) and **S3 Bucket
   Keys**, which reduce KMS requests and cost.
3. A **public access block** with all four settings on.
4. **Lifecycle**: `raw/` moves to STANDARD_IA after 30 days (done) and to **GLACIER after 180
   days**; **noncurrent versions** of any object expire **30 days** after they are replaced.
5. The **`transactions`** table: partitioned by **`dt`** (string), stored as **Parquet**, with
   five columns: `transaction_id` (string), `customer_id` (string), `amount` (double),
   `merchant_category` (string) and `is_fraud` (int).
6. The partition **`dt=2026-12-01`**, stored under `curated/transactions/dt=2026-12-01/`.
7. A **Glue Data Quality** ruleset with these DQDL rules:
   - `RowCount > 0` (done)
   - `IsComplete "transaction_id"` and `IsUnique "transaction_id"`
   - `Completeness "customer_id" > 0.99`
   - `ColumnValues "amount" >= 0`
   - `ColumnValues "merchant_category" in ["grocery", "travel", "electronics", "other"]`

Then **Init**, **Apply** and **Run checks**.

:::note What the emulator does and doesn't do
The local emulator stores the bucket settings, catalog entries and the ruleset exactly as AWS
would, so the checks read them back through the same APIs. It doesn't run Athena queries or
evaluate the ruleset against data; in AWS you would attach the ruleset to the Glue job that writes
each day's partition and fail the job when a rule breaks.
:::

:::tip Why partitions and Parquet?
Athena and Glue read only the columns and the `dt=` folders a query needs, which cuts scan cost
and time. On the exam, "queries are slow and expensive on CSV" almost always points to columnar
formats plus partitioning.
:::

**Explore:** `aws s3api get-bucket-lifecycle-configuration --bucket ml-data-lake` and
`aws glue get-partitions --database-name ml_lake --table-name transactions` show what Terraform
created.
