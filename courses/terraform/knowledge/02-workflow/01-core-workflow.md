---
title: Write, plan, apply
minutes: 20
objectives:
  - Describe the core workflow and what each command does
  - Know when `terraform init` must run again and what it creates
  - Read a plan, including its action symbols
  - Use saved plans, `-auto-approve` and `-detailed-exitcode` correctly
key_points:
  - "The core workflow is write → plan → apply: `init` prepares the directory, `plan` previews, `apply` changes, `destroy` removes everything"
  - "`terraform init` installs providers and modules into `.terraform/`, configures the backend and writes `.terraform.lock.hcl`; run it again after adding a provider or module or changing the backend"
  - "`fmt` rewrites files in the canonical style, and `validate` checks syntax and internal consistency without calling any API"
  - "Plan symbols: `+` create, `-` destroy, `~` update in place, `-/+` destroy then recreate, `+/-` create the replacement first, `<=` read a data source"
  - "`terraform apply tfplan` applies a saved plan exactly, without asking; without a plan file, apply plans first and asks for `yes` unless you pass `-auto-approve`"
  - Commit `.terraform.lock.hcl`; never commit `.terraform/`, state files or saved plans
pretest: [tf-plan-purpose, tf-init-when]
labs: [first-resource]
---

Everything you do with Terraform follows one short loop. HashiCorp describes it as **write →
plan → apply**; in practice there is an `init` step at the start and, when you are finished, a
`destroy`:

```mermaid
flowchart LR
  write[Write .tf files] --> init[terraform init]
  init --> plan[terraform plan]
  plan --> apply[terraform apply]
  apply -- change the code --> write
  apply -. when finished .-> destroy[terraform destroy]
```

| Command | What it does |
|---|---|
| `terraform init` | Prepares the working directory: configures the backend, installs providers and modules into `.terraform/`, writes `.terraform.lock.hcl` |
| `terraform fmt` | Rewrites `.tf` files in the canonical style |
| `terraform validate` | Checks syntax and internal consistency — without contacting any API |
| `terraform plan` | Shows what would change, comparing configuration, state and the real world |
| `terraform apply` | Makes the changes, after a plan and your confirmation |
| `terraform destroy` | Deletes everything this configuration manages |

## Initialise: `terraform init`

`init` is always the first command in a new or freshly cloned working directory. It:

1. configures the **backend** — where state is stored (a local file unless you say otherwise);
2. downloads the **providers** your configuration needs into `.terraform/providers`;
3. downloads any **modules** you call into `.terraform/modules`;
4. writes the **dependency lock file**, `.terraform.lock.hcl`, recording the exact provider
   versions and checksums it chose.

`init` is safe to run as often as you like. You *must* run it again when you add or change a
provider or module, or change the backend configuration; other commands will remind you. Some
useful flags: `-upgrade` picks the newest provider and module versions your constraints allow,
`-reconfigure` ignores the existing backend settings, and `-migrate-state` copies state to a new
backend.

:::warning What goes in Git
Commit `.terraform.lock.hcl` so that every teammate and CI run uses the same provider builds.
Never commit the `.terraform/` folder (it holds downloaded binaries), state files or saved plans
(both can contain secrets).
:::

```card
id: c-wf-init-again
front: When must you run `terraform init` again in an existing working directory?
back: After adding or changing a provider or module (source or version), or changing the backend configuration. Running it at other times is harmless.
```

## Tidy and check: `fmt` and `validate`

`terraform fmt` rewrites your files in the canonical style — alignment, indentation, spacing —
so diffs show real changes rather than whitespace. `terraform fmt -check` changes nothing and
exits non-zero if any file needs formatting, which makes it ideal for CI; add `-recursive` to
include subfolders.

`terraform validate` checks that the configuration is syntactically valid and internally
consistent: references point at things that exist, required arguments are set, types match. It
needs an initialised directory (it uses provider schemas) but **never calls a cloud API**, so it
cannot tell you that a bucket name is already taken or that your credentials have expired.

```question
id: tf-validate-catches
prompt: Which problem will `terraform validate` report?
choices:
  - text: An output references `var.region`, but no variable `region` is declared
    correct: true
  - text: The S3 bucket name in the configuration is already used by another AWS account
    why: Bucket names are checked by AWS during apply; validate never calls the API.
  - text: Your AWS credentials expired an hour ago
    why: Credentials are only used when Terraform talks to AWS, during plan and apply.
  - text: Someone deleted one of the managed servers in the console
    why: Drift is detected by refreshing during plan; validate does not look at real infrastructure.
explanation: "`validate` checks the configuration itself — syntax, references, types and required arguments."
```

## Preview: `terraform plan`

`plan` is a dry run. Terraform refreshes its knowledge of the real objects it manages, compares
them with your configuration and prints the actions it would take. It changes nothing, so it is
always safe to run.

```text
  # aws_s3_bucket.logs will be created
  + resource "aws_s3_bucket" "logs" {
      + arn    = (known after apply)
      + bucket = "app-logs"
      + id     = (known after apply)
    }

Plan: 1 to add, 0 to change, 0 to destroy.
```

Each resource gets an action symbol:

| Symbol | Meaning |
|---|---|
| `+` | create |
| `-` | destroy |
| `~` | update in place |
| `-/+` | destroy, then create a replacement (an argument cannot be changed in place) |
| `+/-` | create the replacement first, then destroy the old one (`create_before_destroy`) |
| `<=` | read a data source during apply |

Values shown as **(known after apply)** — IDs, ARNs, IP addresses — are chosen by the cloud
provider when the resource is created, so Terraform cannot know them yet.

```question
id: tf-plan-replace-symbol
prompt: In a plan, a resource is marked `-/+`. What will Terraform do?
choices:
  - text: Destroy the existing object, then create a replacement
    correct: true
  - text: Create the replacement first, then destroy the old object
    why: That is `+/-`, used when `create_before_destroy` is set.
  - text: Update the object in place
    why: In-place updates are shown with `~`.
  - text: Read a data source
    why: Data source reads are shown with `<=`.
explanation: Changing an argument that the provider cannot update in place, such as some names, forces replacement. Read these lines carefully — replacement means downtime or data loss for some resources.
```

Two flags are worth knowing early:

- `-out=tfplan` saves the plan to a file. Applying that file later applies **exactly** those
  actions — nothing more.
- `-detailed-exitcode` makes `plan` exit with `0` when there are no changes, `1` on error and `2`
  when there are changes — handy in scripts and drift checks.

:::tip Learning tip
In the labs, click **Plan** before **Apply** and *predict* the plan first: how many resources to
add, change, destroy? Making a prediction before seeing the answer makes it stick.
:::

## Change: `terraform apply`

`terraform apply` without arguments creates a fresh plan, shows it, and waits until you type
`yes`. With `-auto-approve` it skips the question (fine in a lab, risky in production).
`terraform apply tfplan` applies a saved plan without asking, because you approved it when you
saved it; if the state has changed since the plan was made, Terraform refuses to apply a stale
plan.

Terraform creates independent resources in parallel (ten at a time by default). If an error
stops it halfway, the resources it did create are recorded in state; fix the problem and run
`apply` again to finish — Terraform does not roll back.

```card
id: c-wf-saved-plan
front: What is the difference between `terraform apply` and `terraform apply tfplan`?
back: Plain `apply` makes a new plan and asks for confirmation. Applying a saved plan file runs exactly the saved actions without prompting, and fails if the state changed since the plan was made.
```

## Clean up: `terraform destroy`

`terraform destroy` removes every resource the configuration manages; it is a shortcut for
`terraform apply -destroy`, and `terraform plan -destroy` previews it. Removing a single
resource is simpler: delete its block from the code and apply, and Terraform destroys it.

## Other everyday commands

- `terraform show` — print the current state, or a saved plan file, in readable form.
- `terraform output` — print the root module's outputs (`-json` or `-raw` for scripts).
- `terraform state list` — list every resource address Terraform manages.
- `terraform console` — try expressions interactively against your configuration and state.
- `terraform providers` and `terraform version` — see which providers and versions are in use.

```reflect
prompt: Why is it worth reading every plan before applying, even in a lab?
answer: The plan is the last point where a mistake costs nothing. Reading it catches unintended replacements and deletions, and predicting it first trains your mental model of how Terraform works.
```
