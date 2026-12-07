---
title: Running Terraform in a pipeline
minutes: 25
objectives:
  - Design a pipeline that plans on pull requests and applies on merge
  - Run Terraform non-interactively and use saved plans safely
  - Check plans automatically with policies written against JSON plans
  - Secure the pipeline's credentials and choose deployment tooling
key_points:
  - "Pull request: fmt, validate, lint and scan, `plan -out`, show the plan to reviewers, run policy checks. Merge: apply the reviewed plan, with an approval for production"
  - "In automation use `-input=false`, set `TF_IN_AUTOMATION`, and add `-lock-timeout` so concurrent jobs wait for the lock"
  - "`terraform apply tfplan` applies exactly the reviewed plan, and fails if the state changed since (\"Saved plan is stale\"); plan files can contain secrets"
  - "`terraform show -json tfplan` makes the plan machine-readable, so policies (OPA/Conftest, Sentinel, a script) can block risky changes such as deletions"
  - "`-detailed-exitcode` returns 2 when there are changes — useful for drift detection jobs"
  - "Give pipelines short-lived credentials (OIDC), least privilege, and separate roles for plan and apply"
pretest: [tf-ci-saved-plan, tf-ci-input-false]
labs: [ci-pipeline]
---

Running Terraform by hand from laptops does not scale: who applied what, from which branch, with
which credentials? A pipeline answers those questions: every change is planned, reviewed and
applied the same way, by a system with an audit trail.

## The shape of a pipeline

```mermaid
flowchart LR
  pr[Pull request] --> checks["fmt · validate · lint · scan"]
  checks --> plan["plan -out=tfplan"]
  plan --> policy[Policy checks]
  policy --> review[Plan posted for review]
  review --> merge[Merge]
  merge --> approve{"Approval<br/>(production)"}
  approve --> apply["apply tfplan"]
```

On every **pull request**:

1. `terraform fmt -check -recursive`, `terraform init`, `terraform validate`, plus a linter and a
   security scanner.
2. `terraform plan -out=tfplan` for each affected root module.
3. Automated **policy checks** against the plan.
4. The plan summary is posted to the pull request, so reviewers see what will change.

On **merge** to main: apply — to dev and staging automatically, to production after a manual
approval.

## Terraform in automation

Pipelines have no one to answer prompts, so:

```bash
export TF_IN_AUTOMATION=1          # trims advice meant for humans from the output

terraform init -input=false
terraform plan -input=false -lock-timeout=5m -out=tfplan
terraform apply -input=false -lock-timeout=5m tfplan
```

- `-input=false` makes Terraform fail instead of waiting for input, for example for a missing
  variable.
- `-lock-timeout=5m` waits for another job's lock instead of failing at once. Still, run at most
  one pipeline per state at a time — most CI systems can serialise jobs.
- Plan files contain the planned values of every argument — **secrets included**. Store them as
  short-lived, access-controlled artifacts, and delete them after use.
- `terraform plan -detailed-exitcode` exits with 0 for no changes, 1 for errors and **2 for
  changes** — the basis of a nightly drift detection job.

**Applying a saved plan** (`apply tfplan`) skips the approval prompt and does exactly what was
reviewed. If anything changed the state since the plan was made, Terraform refuses:

```text
Error: Saved plan is stale

The given plan file can no longer be applied because the state was changed by
another operation after the plan was created.
```

That is a feature: plan again, review again, apply.

```question
id: tf-ci-stale-plan
prompt: A pipeline saved a plan for a pull request. Before it was applied, another pipeline applied a different change to the same state. What happens when the first pipeline runs `terraform apply tfplan`?
choices:
  - text: Terraform refuses with "Saved plan is stale", and the change must be planned again
    correct: true
  - text: Terraform applies the old plan on top of the new state
  - text: Terraform merges both plans
  - text: Terraform re-plans silently and applies the result
    why: Applying a saved plan never re-plans; that would apply something nobody reviewed.
explanation: Saved plans are tied to the state they were made from.
```

## Policy as code

Reviews catch a lot, but people miss things in a 500-line plan. Policies catch the rest
automatically. Convert the plan to JSON:

```bash
terraform show -json tfplan > plan.json
```

Every planned change is in `resource_changes`, with its `address` and `change.actions` — `["create"]`,
`["update"]`, `["delete"]`, `["delete", "create"]` for a replacement, `["no-op"]`. A policy is code
that reads this and passes or fails. With `jq`, counting deletions is one line:

```bash
jq '[.resource_changes[] | select(.change.actions | index("delete"))] | length' plan.json
```

Typical policies: no deletions or replacements in production without a special label, no security
group open to `0.0.0.0/0` on anything but ports 80 and 443, every resource tagged with an owner,
only approved instance types. Tools range from small scripts to **Open Policy Agent** with
**Conftest**, and HCP Terraform's built-in **Sentinel** and OPA support.

## Credentials and permissions

The pipeline holds the keys to your infrastructure, so protect it:

- **No stored keys.** Use OIDC federation or the runner's IAM role, as in the Secrets module.
- **Least privilege, split by stage.** Pull request jobs — which run code from any branch — get a
  role that can read state and describe resources but not change them. Only the apply job on the
  main branch gets a role that can change things.
- **Separate per environment.** The production role is only available to production jobs, ideally
  only after an approval.

## Tooling

You can build all of this with any CI system and a few scripts. Dedicated tools add pull request
integration, locking and policy for you:

- **Atlantis** — a self-hosted service that plans on pull requests and applies on comment.
- **HCP Terraform** — HashiCorp's service with VCS-driven runs, remote state, policies and approvals
  (next module).
- **Terragrunt** — a wrapper that reduces repetition between many root modules and runs them in
  order.

```card
id: c-ci-flags
front: Which flags and settings matter when Terraform runs in a pipeline?
back: "`-input=false`, `TF_IN_AUTOMATION=1`, `-lock-timeout=…`, `plan -out=tfplan` then `apply tfplan`, `-detailed-exitcode` for drift jobs, `-no-color` for logs, and `terraform show -json tfplan` for policies."
```

```reflect
id: r-ci-design
prompt: Sketch the pipeline you would build for a live repository with dev, staging and production folders. Who can approve what, and which credentials does each job get?
answer: "On pull requests: fmt, validate, lint and security scan, then plan each changed folder with a read-only role and post the plans; policy checks block deletions in prod and open security groups. On merge: apply dev and staging automatically with their own deploy roles, then wait for an approval from a code owner before applying prod with a prod-only role obtained through OIDC. Saved plans are applied, plan files are short-lived artifacts, and jobs for the same state are serialised."
```
