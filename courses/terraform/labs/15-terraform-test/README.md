# Test a module with terraform test

The module in `main.tf` creates an SQS queue and, unless you turn it off, a dead-letter queue (DLQ)
that catches messages consumers keep failing on. The module is finished. Your job is to prove that
it works and keeps working, without deploying it by hand.

You write two kinds of tests:

| | Unit tests: `tests/unit.tftest.hcl` | Integration test: `tests/integration.tftest.hcl` |
|---|---|---|
| Provider | `mock_provider "aws"`: no API calls, invented values | The real AWS provider, here against the emulator |
| Speed | Seconds | Minutes: real queues are created, then destroyed |
| Catches | Mistakes in the module's logic | Mistakes only AWS reports |

1. Click **Init**, then **Unit tests**. The example run `dlq_by_default` passes. Read it: a run
   block sets variables, plans or applies the module, and checks `assert` conditions.
2. Replace the four TODOs in `tests/unit.tftest.hcl` with run blocks, and click **Unit tests**
   after each one:
   - `no_dlq_when_disabled` and the two `rejects_...` runs only need a plan.
   - `redrive_points_at_dlq` compares ARNs, which exist only after an apply. Leave out
     `command = plan`: with the mock provider, the apply creates nothing and invents the ARNs.
   - The `rejects_...` runs pass only if the plan **fails** on the variable named in
     `expect_failures`.
3. Add the second assert to `tests/integration.tftest.hcl`, then click **All tests**. Terraform
   creates both queues in the emulator, checks the assertions and destroys the queues again. This
   takes a few minutes, because the AWS provider waits for SQS to finish each change.
4. **Run checks.** Passing tests are only half the story: a test that can't fail is worthless. So
   the checks also make broken copies of the module, for example one that creates a DLQ even when
   `dead_letter = false`, and run your unit tests against each copy. A good suite fails for every
   broken copy. This is called *mutation testing*.

:::note Leave main.tf alone
The checks always test a fresh copy of the original module, so changes to `main.tf` can't make
them pass.
:::

**Explore:**

- Break the module yourself: change `count = var.dead_letter ? 1 : 0` to `count = 1`, then click
  **Unit tests**. Which run fails, and why are the runs after it skipped? Undo the change.
- Add `command = plan` to `redrive_points_at_dlq` and run it. Read the error: what does Terraform
  suggest? Make the run pass as a plan by giving the DLQ a known ARN:

  ```hcl
  override_resource {
    target          = aws_sqs_queue.dlq
    override_during = plan
    values = {
      arn = "arn:aws:sqs:us-east-1:000000000000:unit-orders-dlq"
    }
  }
  ```

- `terraform test -filter=tests/unit.tftest.hcl -verbose` prints the plan or state behind each
  run. `terraform test -junit-xml=results.xml` writes a report that CI systems can display.
