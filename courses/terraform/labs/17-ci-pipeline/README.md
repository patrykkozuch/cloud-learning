# Build a deployment pipeline

In a team, nobody runs `terraform apply` from a laptop. A pipeline does it, the same way every
time. `pipeline.sh` is a pipeline in miniature, with the two stages a CI system runs:

```mermaid
flowchart LR
  pr["Pull request"] --> plan["pipeline.sh plan<br/>fmt · validate · plan -out · policies"]
  plan --> review["Review the plan"]
  review --> merge["Merge"]
  merge --> apply["pipeline.sh apply<br/>apply tfplan"]
```

`policy.sh` is the gate between them: it reads the plan as JSON and stops the pipeline when a
change breaks a rule. Rule 1, no deletions without approval, is already written.

1. **Formatting.** Click **Init**, then **Pipeline: plan**. It stops at its first step:
   `terraform fmt -check` found a file that isn't formatted. A pipeline only checks; fix the file
   yourself by running `terraform fmt` in the terminal, then click **Pipeline: plan** again.
2. **Save the plan.** In `pipeline.sh`, replace the two TODOs in the plan stage:

   ```bash
   terraform plan -input=false -lock-timeout=1m -out=tfplan
   terraform show -json tfplan > plan.json
   ```

   - `-input=false`: there is nobody to answer prompts, so fail instead of waiting.
   - `-lock-timeout=1m`: if another job holds the state lock, wait for it instead of failing.
   - `-out=tfplan`: save the plan, so that the apply stage applies exactly what was reviewed.

   Run the plan stage. Then look at what the policies see:
   `jq '.resource_changes[] | {address, actions: .change.actions}' plan.json`.
3. **Rule 2: open ports.** Replace the TODO for rule 2 in `policy.sh`:

   ```bash
   check '.resource_changes[]
     | select(.type == "aws_vpc_security_group_ingress_rule")
     | select(.change.actions | index("create") or index("update"))
     | .change.after as $rule
     | select($rule.cidr_ipv4 == "0.0.0.0/0")
     | select(($rule.from_port == $rule.to_port and ($rule.from_port == 80 or $rule.from_port == 443)) | not)
     | "\(.address) opens port \($rule.from_port) to the internet"'
   ```

   Test it: add `public_ports = [80, 443, 22]` to `terraform.tfvars` and run the plan stage. The
   policy stops the pipeline. Remove the line again.
4. **Rule 3: owners.** Every resource must say which team owns it. Replace the TODO for rule 3:

   ```bash
   check '.resource_changes[]
     | select(.change.actions | index("create") or index("update"))
     | select(.change.after.tags_all != null or .change.after_unknown.tags_all != null)
     | select(.change.after.tags_all.owner == null)
     | "\(.address) has no owner tag"'
   ```

   Run the plan stage: every resource fails. Fix the **configuration**, not the policy: in
   `providers.tf`, add a `default_tags` block to the provider, with the tag `owner = "team-web"`.
   Run the plan stage until the policies pass.
5. **Apply the saved plan.** In the apply stage, replace the TODO with
   `terraform apply -input=false -lock-timeout=1m tfplan`, then click **Pipeline: apply**. There
   is no prompt: a saved plan has already been reviewed.
6. **A stale plan.** Set `release = "1.1.0"` in `terraform.tfvars` and run the plan stage. Before
   you apply, a colleague's pipeline deploys a hotfix to the same state. Play the colleague in the
   terminal:

   ```bash
   terraform apply -auto-approve -var release=1.0.1
   ```

   Now click **Pipeline: apply**. Terraform refuses: the plan is stale, because the state changed
   after the plan was made. Applying it anyway would undo the hotfix without anyone reviewing
   that. Run the plan stage again, read the new plan (1.0.1 to 1.1.0), and apply it.
7. **Run checks.** They test `policy.sh` against saved plans with open ports, missing tags and
   deletions, and run your plan stage in a copy of the workspace.

**Explore:**

- Drift detection: `terraform plan -detailed-exitcode; echo $?` prints 0 when nothing changed.
  Change the parameter behind Terraform's back with
  `aws ssm put-parameter --name /pipeline/release --value 9.9.9 --overwrite` and run it again:
  exit code 2. A nightly job can alert on that. Run both pipeline stages to undo the change.
- `terraform show tfplan` before an apply: plan files hold every planned value, secrets
  included. That's why the apply stage deletes them.
- Break a jq filter in `policy.sh` with a typo and run the plan stage. Does the broken policy let
  the plan through? Read the `check` function to see why it doesn't.
- Rename the security group and run the plan stage: rule 1 blocks the replacement. How would you
  let an approved replacement through? Try `ALLOW_DESTROY=1 bash pipeline.sh plan`, then change
  the name back.
