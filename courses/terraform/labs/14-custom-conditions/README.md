# Guard rails with custom conditions

This configuration deploys a queue with a dead-letter queue (DLQ). Your job is to make it hard to
misuse. Each kind of condition guards something different:

| Kind | Guards | On failure |
|---|---|---|
| `validation` | One variable's value, possibly compared with others | Error before planning |
| `postcondition` | What a resource or data source turned out to be (`self`) | Error |
| `precondition` | An assumption about other objects | Error before the change |
| `check` | Anything about the running system | Warning only |

1. In `variables.tf`, add validations to `environment`, `retention_days` and
   `visibility_timeout_seconds`. `queue_name` shows an example.
2. In `main.tf`, add a **postcondition** to `data.aws_caller_identity.current`: a run with
   credentials for another account must stop before it changes anything.
3. Add a **precondition** to `aws_sqs_queue.main`: the DLQ must keep messages longer than the
   queue does. Otherwise a message that fails late expires before anyone can inspect it.
4. Add the `oncall_contact` **check** block. **Plan**: the missing parameter gives a warning, and
   the plan still succeeds. **Apply**.
5. The platform team sets the contact, which is outside this configuration:

   ```bash
   aws ssm put-parameter --name /conditions/oncall --type String --value orders-team
   ```

   Plan again: the warning is gone. Then **Run checks**. The checks make plans with values such as
   `-var retention_days=14` and `-var allowed_account_id=111111111111`, and read the errors.

**Explore:**

- Try each guard yourself: `terraform plan -var environment=Prod`,
  `terraform plan -var consumer_timeout_seconds=90`, `terraform plan -var retention_days=14`.
  In which order does Terraform report validations, preconditions and postconditions?
- Make the precondition fail and compare its error with a validation error. Which values does
  Terraform print to help you?
- Save a plan and look at the check results:
  `terraform plan -out=tfplan && terraform show -json tfplan | jq '.checks[] | {address: .address.to_display, status}'`.
