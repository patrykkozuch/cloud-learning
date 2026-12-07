# Queues from data with for_each

The shop needs queues: some keep messages longer, some need a dead-letter queue (DLQ), and next
month there will be more. Write the code once and let the data in `terraform.tfvars` decide.

```hcl
variable "queues" {
  type = map(object({
    retention_days = optional(number, 4)    # missing attributes get these defaults
    dead_letter    = optional(bool, false)
  }))
}
```

1. In `main.tf`, give `aws_sqs_queue.this` a `for_each` over `var.queues` and set the retention.
2. Add `aws_sqs_queue.dlq`: a DLQ only for the queues with `dead_letter = true`.
   `aws_sqs_queue_redrive_policy.this` is already written. Notice its `for_each =
   aws_sqs_queue.dlq`: it loops over another resource's instances.
3. In `outputs.tf`, build `queue_urls` and `dead_letter_queues` with `for` expressions.
4. **Init**, **Plan**, **Apply**. Read the addresses in the plan, such as
   `aws_sqs_queue.this["orders"]`.
5. Add the `refunds` queue in `terraform.tfvars`. Plan before you apply: is anything changed
   besides the new queue? Then **Apply** and **Run checks**.

**Explore:**

- `terraform console`: try `aws_sqs_queue.this["orders"].arn`, `keys(aws_sqs_queue.dlq)` and
  `{ for name, q in var.queues : name => q.retention_days }`.
- Remove `invoices` from `terraform.tfvars` and plan, but don't apply. Only the invoices
  queue, its DLQ and its redrive policy would go. With `count` and a list, which queues would
  the plan touch? Put invoices back.
- Change the redrive policy's `for_each` to `var.queues` and plan. Why does `each.value.arn`
  break, and what is `each.value` now? Even with a fix for that, what would go wrong for
  `reports`? Change it back.
