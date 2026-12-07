# Design a DynamoDB table for its access patterns

The order service stores orders in DynamoDB. The first version only ever fetched one order of
one customer, so the table has a partition key `customer_id`, a sort key `order_id` — and
nothing else. New features need more:

| # | Access pattern | Served by |
|---|---|---|
| 1 | Get order *o* of customer *c* | The table's primary key (already works) |
| 2 | List customer *c*'s orders, newest first | Local secondary index **by-date** — same partition key, sort key `created_at` |
| 3 | List all orders in status *s*, oldest first (fulfilment queue) | Global secondary index **by-status** — partition key `status`, sort key `created_at` |

And some operational requirements:

- Traffic is **spiky and unpredictable** (flash sales), and the team doesn't want to plan capacity.
- **Draft orders** (status `DRAFT`) carry an `expires_at` attribute and must disappear after it.
- Accidental overwrites must be **recoverable** to any second of the last weeks.
- An **order events** consumer needs every change, with the item **before and after** it.

```mermaid
flowchart LR
  subgraph table[saa-orders]
    pk["customer_id + order_id"]
  end
  table --> lsi["by-date (LSI)<br/>customer_id + created_at"]
  table --> gsi["by-status (GSI)<br/>status + created_at"]
  table --> stream[[Stream: old and new images]]
  stream --> consumer[Order events consumer]
```

Work in `table.tf`:

1. Switch to **on-demand** capacity: `billing_mode = "PAY_PER_REQUEST"`, without
   `read_capacity` and `write_capacity`.
2. Add an `attribute` for `created_at` (string) and a `local_secondary_index` named `by-date`
   with `range_key = "created_at"` and `projection_type = "ALL"`. Read the plan: why must
   Terraform **replace** the table?
3. Add an `attribute` for `status` (string) and a `global_secondary_index` named `by-status`.
   Its keys are `key_schema` blocks:

   ```hcl
   key_schema {
     attribute_name = "status"
     key_type       = "HASH"
   }
   ```

   Add the `RANGE` key yourself. Project only what the fulfilment screen shows:
   `projection_type = "INCLUDE"` and `non_key_attributes = ["total"]`.
4. Add a `ttl` block for `expires_at`.
5. Add a `point_in_time_recovery` block.
6. Turn on the stream with the view type the consumer needs.
7. **Apply**, then **Run checks**.

:::note About the emulator
The emulator stores items and answers queries, so the commands below return real results.
Expired items are not removed the moment they expire — on AWS, TTL deletes them in the
background, typically within a few days — so queries that must hide them should filter on
`expires_at`. On AWS, this table costs almost nothing while idle: on-demand tables charge per
request and per GB stored.
:::

**Explore:**

- Load sample orders, then query each access pattern:

  ```bash
  aws dynamodb batch-write-item --request-items file://seed.json
  aws dynamodb query --table-name saa-orders --index-name by-date \
    --key-condition-expression "customer_id = :c" \
    --expression-attribute-values '{":c": {"S": "c-100"}}' --no-scan-index-forward
  aws dynamodb query --table-name saa-orders --index-name by-status \
    --key-condition-expression "#s = :s" --expression-attribute-names '{"#s": "status"}' \
    --expression-attribute-values '{":s": {"S": "PENDING"}}'
  ```

  Which attributes does the `by-status` query return? Why is `expires_at` missing?
- Try the fulfilment query **without** the index: `aws dynamodb scan --table-name saa-orders --filter-expression ...`.
  How much would a scan read on a table with ten million orders?
- `status` has only a handful of values. What happens to a `by-status` partition during a flash
  sale when every new order is `PENDING`, and how could write sharding (`PENDING#0` to
  `PENDING#9`) help?
