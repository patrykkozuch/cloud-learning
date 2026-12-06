---
title: Write, plan, apply
minutes: 15
objectives:
  - Explain what each command of the core workflow does
  - Know when `terraform init` must run again
  - Read resource addresses and references
key_points:
  - "`terraform init` prepares the working directory: downloads providers and modules into .terraform and writes the dependency lock file"
  - "`terraform plan` compares configuration, state and real infrastructure and proposes changes; `terraform apply` makes them"
  - Commit `.terraform.lock.hcl` so everyone uses the same provider versions; never commit `.terraform/` or state files
  - "Resources are referenced as `<type>.<name>.<attribute>`, for example `aws_s3_bucket.logs.arn`"
pretest: [tf-plan-purpose, tf-init-when]
labs: [first-resource]
---

Terraform turns *desired state* written in HCL into API calls. The everyday loop is short:

```mermaid
flowchart LR
  write[Write .tf files] --> init[terraform init]
  init --> plan[terraform plan]
  plan --> apply[terraform apply]
  apply -- change the code --> write
  apply -. when finished .-> destroy[terraform destroy]
```

## The commands

| Command | What it does |
|---|---|
| `terraform init` | Downloads providers and modules into `.terraform/`, configures the backend, writes `.terraform.lock.hcl` |
| `terraform fmt` | Rewrites files in the canonical style |
| `terraform validate` | Checks syntax and internal consistency — without contacting any API |
| `terraform plan` | Shows what would change, comparing configuration, state and the real world |
| `terraform apply` | Makes the changes (after a plan and confirmation, unless `-auto-approve`) |
| `terraform destroy` | Deletes everything this configuration manages |

Run `init` again whenever you add a provider or module, or change the backend.

:::tip Learning tip
In the labs, click **Plan** before **Apply** and *predict* the plan first: how many resources to
add, change, destroy? Making a prediction before seeing the answer makes it stick.
:::

## Resources and references

```hcl
resource "aws_s3_bucket" "logs" {
  bucket = "app-logs"
}

output "logs_arn" {
  value = aws_s3_bucket.logs.arn
}
```

The address of the bucket is `aws_s3_bucket.logs`; its attributes — like `arn` — are known after
apply. References also tell Terraform the order to create things in: it builds a dependency
graph and runs independent operations in parallel.

```question
id: tf-reference
prompt: How do you refer to the `arn` attribute of `resource "aws_s3_bucket" "logs"`?
choices:
  - text: "`aws_s3_bucket.logs.arn`"
    correct: true
  - text: "`resource.aws_s3_bucket.logs.arn`"
  - text: "`logs.arn`"
  - text: "`${aws_s3_bucket.logs}.arn`"
domain: config
explanation: References use `<resource type>.<name>.<attribute>`.
```

```card
front: What does `terraform validate` check — and what does it not?
back: Syntax and internal consistency (types, references, required arguments). It does not contact providers' APIs or check that resources exist.
```

```reflect
prompt: Why is it worth reading every plan before applying, even in a lab?
answer: The plan is the last point where a mistake costs nothing. Reading it catches unintended replacements and deletions, and predicting it first trains your mental model of how Terraform works.
```
