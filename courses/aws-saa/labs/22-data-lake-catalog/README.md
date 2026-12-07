# Catalog and govern the sales data lake

The web shop's orders land in the `saa-sales-lake` bucket in two zones. The shop systems drop
raw CSV exports into `raw/orders/`, and a nightly ETL job writes cleaned Parquet files into
`curated/orders/`, one folder per day. Analysts want to query both with Amazon Athena, and the
security team wants one place to decide who sees which data.

Build the catalog and the governance around the lake.

```mermaid
flowchart LR
  shop[Shop systems] -->|CSV exports| raw[(raw/orders/<br/>ingest_date=...)]
  etl[Nightly ETL job] -->|Parquet| cur[(curated/orders/<br/>order_date=...)]
  crawler[saa-raw-orders crawler<br/>02:00 UTC, new folders only] -->|reads| raw
  crawler -->|creates raw_ tables| db
  subgraph catalog[Glue Data Catalog]
    db[(saa_sales)] --- orders[orders table<br/>partition projection]
  end
  orders -.->|describes| cur
  lf{{Lake Formation}} -->|permissions| catalog
  analysts[saa-analysts] -->|Athena| lf
```

`existing.tf` has the bucket, a sample raw export, and two roles: `saa-analysts` for the
analysts and `saa-lake-admin` for the data platform team. Build the rest.

**Requirements**

1. A Glue Data Catalog database named `saa_sales`.
2. A crawler named `saa-raw-orders` that catalogs the raw exports in
   `s3://saa-sales-lake/raw/orders/` into `saa_sales`:
   - its tables get the prefix `raw_`;
   - it runs every day at 02:00 UTC;
   - each run crawls only the folders added since the previous run.
3. The crawler runs as its own role, `saa-glue-crawler`, trusted by Glue, with the AWS managed
   policy `AWSGlueServiceRole` and read access to `raw/orders/` — and nothing else in the
   bucket.
4. A table named `orders` in `saa_sales` for the curated Parquet files in
   `s3://saa-sales-lake/curated/orders/`, with these columns:

   | Column | Type |
   | --- | --- |
   | `order_id` | `string` |
   | `customer_email` | `string` |
   | `country` | `string` |
   | `total` | `decimal(10,2)` |
   | `order_ts` | `timestamp` |

   The table is partitioned by `order_date` (a `string`), the day in the folder name:
   `curated/orders/order_date=2026-12-01/`.
5. Athena finds the partitions with **partition projection**, not crawlers: `order_date` is a
   date in the format `yyyy-MM-dd`, from `2024-01-01` up to `NOW`, and the storage location
   template is `s3://saa-sales-lake/curated/orders/order_date=${order_date}/`.
6. Lake Formation governs the lake:
   - `saa-lake-admin` is a data lake administrator (keep the identity that runs Terraform an
     administrator as well, or it cannot grant permissions);
   - new databases and tables no longer give `IAM_ALLOWED_PRINCIPALS` access by default, and
     the `saa_sales` database is created after that change;
   - the bucket is registered with Lake Formation.
7. Lake Formation permissions, none of them grantable:
   - the crawler's role may create tables in `saa_sales` (and update and describe them, but not
     drop anything), and has data location access to the bucket;
   - `saa-analysts` has `DESCRIBE` on `saa_sales` and nothing more for now.

**Apply**, then **Run checks**.

:::note About the emulator
The emulator stores the Data Catalog and the Lake Formation settings and permissions, and the
checks read them back, but its crawlers don't read any data and it doesn't run Athena queries.
It doesn't support grants on single tables or columns either, which is why the analysts only
get `DESCRIBE` here. When Terraform removes a Lake Formation grant, to replace it or on
**Destroy**, the emulator confirms the removal differently from AWS and Terraform reports
`unable to revoke LakeFormation Permissions`. The grant is gone anyway: run **Apply** again
(**Destroy** retries by itself). On AWS, Athena charges for the data each query scans (about 5
dollars per TB), the crawler for the time it runs, and the Data Catalog only beyond a million
objects, so this lab costs almost nothing.
:::

**Explore:**

- Look at what you built through the Glue and Lake Formation APIs:

  ```bash
  aws glue get-table --database-name saa_sales --name orders --query "Table.Parameters"
  aws lakeformation list-permissions --query "PrincipalResourcePermissions[].[Principal.DataLakePrincipalIdentifier, Permissions]"
  ```

- In a real account, analysts also need `SELECT` on `orders`, but not the customers' email
  addresses. A column-level grant does that:

  ```hcl
  resource "aws_lakeformation_permissions" "analysts_orders" {
    principal   = aws_iam_role.analysts.arn
    permissions = ["SELECT"]

    table_with_columns {
      database_name         = aws_glue_catalog_database.sales.name
      name                  = aws_glue_catalog_table.orders.name
      wildcard              = true
      excluded_column_names = ["customer_email"]
    }
  }
  ```

  With dozens of tables, grants like this multiply. How would **LF-tags** (for example
  `sensitivity = pii`) keep the number of grants small?
- An analyst runs `SELECT country, sum(total) FROM orders WHERE order_date = '2026-12-01'
  GROUP BY country`. Which files does Athena read, and how much would the same query scan
  without the `WHERE` clause, or if the data were CSV instead of Parquet?
- Why does the curated table use partition projection while the raw zone uses a crawler? What
  would go wrong if the crawler also crawled `curated/` every night?
