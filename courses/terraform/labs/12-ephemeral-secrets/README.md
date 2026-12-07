# Keep a password out of the state

`main.tf` generates a database password, stores it in Secrets Manager and copies it to
Parameter Store for a legacy service. The password is never written in the code, and plans show
it as `(sensitive value)`. Yet anyone who can read the state can read the password.

## Step 1: find the password

1. **Init** and **Apply**.
2. `terraform show` hides the password. Now ask the state directly:

   ```bash
   terraform state pull | jq -r '.resources[] | select(.type == "random_password") | .instances[0].attributes.result'
   ```

   Then count how often the real password, as stored in Secrets Manager, appears in the state:

   ```bash
   PASSWORD="$(aws secretsmanager get-secret-value --secret-id ephemeral-lab/db-password --query SecretString --output text)"
   terraform state pull | jq --arg p "$PASSWORD" '[.. | strings | select(. == $p)] | length'
   ```

   Three times: once for each resource that touches it.

## Step 2: rebuild it with ephemeral values

3. Change `random_password` into an **ephemeral resource**.
4. Give the secret version the password through the **write-only** argument
   `secret_string_wo`, with `secret_string_wo_version = 1`.
5. Add an **ephemeral** `aws_secretsmanager_secret_version` that reads the stored password back.
   It needs `depends_on` on the secret version resource, so it reads only after the write.
6. Set the parameter with `value_wo` from that ephemeral read, with `value_wo_version = 1`.
7. **Plan**. How are the write-only arguments shown? **Apply**, then run the count from step 2
   again (fetch `PASSWORD` again first).

## Step 3: rotate

8. A new password is generated on every run, but nothing changes. Plan again and see for
   yourself. Write-only values are sent only when their version changes. Set both versions to
   `2` and **Apply**.
9. **Run checks**.

**Explore:**

- Try `value = ephemeral.random_password.db.result` on the parameter (the ordinary
  argument) and plan. Read the error, then undo it.
- Add `output "password" { value = ephemeral.random_password.db.result }` and plan. Why can a
  root module never output an ephemeral value? Remove it again.
- On real AWS, `manage_master_user_password = true` on an RDS database lets AWS generate and
  rotate the password itself. Terraform never sees it at all.
