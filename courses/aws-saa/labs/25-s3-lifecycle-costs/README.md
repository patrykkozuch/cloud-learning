# Cut the storage bill

The order platform's storage bill grows every month. Everything sits in its most expensive
option: two years of application logs in S3 Standard, with every replaced version kept forever;
the parts of failed uploads that never finished; customer documents that are rarely opened but
must download instantly when they are; a gp2 volume created years ago; and an audit table that is
mostly storage. Someone tried to help by turning on Intelligent-Tiering's archive tiers for the
documents — which would make old invoices take hours to download.

| # | Requirement |
|---|---|
| 1 | Logs in `saa-orders-logs` stay in S3 Standard for **30 days** (troubleshooting reads them), then move to **Standard-IA**. After **90 days**, only auditors read them, with two days' notice: move them to **Glacier Deep Archive**. Delete them after **2 years** (730 days) |
| 2 | Replaced versions of log files are deleted **30 days** after they're replaced |
| 3 | Both buckets clean up **incomplete multipart uploads** after **7 days** |
| 4 | Documents in `saa-orders-documents` move to **Intelligent-Tiering** as soon as they're uploaded, and every document stays **downloadable immediately** |
| 5 | The reports volume `saa-orders-reports` is **gp3**, with 3,000 IOPS and 125 MB/s, changed in place |
| 6 | The `saa-orders-audit` table uses the **Standard-IA table class** |

```mermaid
flowchart LR
  subgraph logs[saa-orders-logs]
    std[Standard<br/>days 0-30] --> ia[Standard-IA<br/>days 30-90] --> da[Deep Archive<br/>days 90-730] --> del[Deleted]
  end
  subgraph docs[saa-orders-documents]
    up[Upload] --> it[Intelligent-Tiering<br/>frequent, infrequent and<br/>archive instant access tiers]
  end
```

Complete the **TODOs** in `storage.tf` and `data.tf`, then **Init**, **Apply** and
**Run checks**:

1. Add an `aws_s3_bucket_lifecycle_configuration` for the logs bucket with one rule that has
   `status = "Enabled"`, an empty `filter {}`, two `transition` blocks (`STANDARD_IA` at 30 days,
   `DEEP_ARCHIVE` at 90) and an `expiration` block. Add
   `depends_on = [aws_s3_bucket_versioning.logs]`.
2. In the same rule, add:

   ```hcl
   noncurrent_version_expiration {
     noncurrent_days = 30
   }
   ```

3. Add an `abort_incomplete_multipart_upload` block with `days_after_initiation = 7` to the rule.
4. Delete the `aws_s3_bucket_intelligent_tiering_configuration`, and give the documents bucket its
   own lifecycle configuration with a `transition` to `INTELLIGENT_TIERING` at `days = 0` and the
   same multipart upload cleanup.
5. Change the volume's `type` to `gp3`, and set `iops = 3000` and `throughput = 125`.
6. Set the table's `table_class` to `STANDARD_INFREQUENT_ACCESS`.

Before you apply, compare what changes in place and what would be replaced:

```bash
terraform plan
```

:::note About the emulator
The emulator stores the lifecycle rules and the table and volume settings, but it doesn't move
objects between storage classes or bill anything. On AWS, lifecycle actions run asynchronously,
some time after the date in the rule, and by default skip objects smaller than 128 KB, whose
transition fees would cost more than they save. Standard-IA bills at least 30 days and 128 KB per object plus a fee per GB
read; Deep Archive bills at least 180 days and restores in up to 12 hours (48 for bulk).
Intelligent-Tiering has no retrieval fees but a small monthly charge per monitored object; objects
under 128 KB aren't monitored and stay in the frequent access tier. In-place volume changes run
while the volume stays attached, and the next one can start 6 hours later. A table can change its
class twice in 30 days.
:::

**Explore:**

- The logs arrive as millions of 20 KB files. Why would the lifecycle rule save little here, and
  how would you change the way logs are written?
- How would you find out, before writing rules, how often each prefix in a bucket is read? Look
  up **S3 Storage Class Analysis** and **S3 Storage Lens**.
- An auditor deletes a batch of logs 40 days after they reached Deep Archive. What do you pay for
  them?
- When would Glacier Instant Retrieval have been the better class for the logs after 90 days?
