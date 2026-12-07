# Your first module

Every team needs queues, and every queue needs a dead-letter queue (DLQ) for messages that keep
failing. That is a pattern worth writing once, as a module. This lab is a worked example:
`modules/queue/` is nearly done, and you complete it and call it twice.

```text
main.tf, outputs.tf        the root module: calls the module and exposes results
modules/queue/
  variables.tf             inputs: name, max_receive_count, tags
  main.tf                  two queues and a local value
  outputs.tf               outputs: url, arn, and the DLQ's ARN (yours to add)
```

1. Read `modules/queue/variables.tf` and `main.tf`. Which variable has no default, and so must
   be set by every caller?
2. Complete the `redrive_policy` in `modules/queue/main.tf`, and add the `dlq_arn` output in
   `modules/queue/outputs.tf`.
3. In the root `main.tf`, add the `payments` module call. In `outputs.tf`, add `queue_urls`.
4. Click **Init**: Terraform installs the module. Then **Plan**. Before you read the plan,
   predict how many resources it adds.
5. **Apply** and **Run checks**.

**Explore:**

- Run `terraform state list`. How are resources inside a module addressed?
- Try to read a resource inside the module from the root: add an output with
  `module.orders.aws_sqs_queue.dlq.arn` and run `terraform validate`. What does the error tell
  you about module boundaries? Remove the output again.
- Change `max_receive_count` for payments to 4 and plan. Which resource changes, and is it an
  in-place update?
- Rename the module block `orders` to `shop_orders` and plan, but don't apply. Terraform
  wants to destroy and recreate both queues. The Lifecycle module shows how to rename without
  that.
