---
title: Variables, outputs and locals
minutes: 20
objectives:
  - Declare input variables with a type, description, default and validation
  - Set variable values and predict which value wins
  - Mark values as sensitive and know what that does and does not do
  - Expose results with outputs and name intermediate values with locals
key_points:
  - Input variables are a module's parameters, outputs its return values, and locals its private named expressions
  - A variable without a default is required; Terraform prompts for it unless you pass `-input=false`
  - "Precedence, lowest to highest: default, `TF_VAR_` environment variables, `terraform.tfvars`, `terraform.tfvars.json`, `*.auto.tfvars` (alphabetical), then `-var` and `-var-file` in command-line order"
  - "`sensitive = true` hides a value in plan and output text, but it is still stored in plain text in state"
  - An output that uses a sensitive value must be marked sensitive itself
pretest: [tf-var-precedence, tf-var-required]
labs: [variables-outputs]
---

Hard-coded values make a configuration rigid: to deploy a second copy with a different name or
size, you would have to copy and edit the files. Terraform gives modules three kinds of named
values, which map neatly onto a function in a programming language:

| Terraform | Like a function's | Referenced as |
|---|---|---|
| Input variable | parameter | `var.<name>` |
| Output value | return value | `module.<module>.<name>` (from the caller) |
| Local value | local variable | `local.<name>` |

## Input variables

```hcl
variable "environment" {
  description = "Deployment environment: dev, staging or prod."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "The environment must be one of: dev, staging, prod."
  }
}

resource "aws_s3_bucket" "data" {
  bucket = "app-${var.environment}-data"
}
```

Every argument is optional, but well-written variables have all of them:

- `description` documents the variable for users and tools.
- `type` rejects wrong values early — a `number` variable will not accept `"ten"`.
- `default` makes the variable optional. **Without a default, the variable is required**:
  Terraform asks for it interactively, or fails when run with `-input=false`, as in CI.
- `validation` blocks add your own rules. The condition must be true for the value to be
  accepted; otherwise Terraform stops before planning and prints `error_message`. Since Terraform
  1.9 a condition may refer to other variables too, not only the one being validated.
- `sensitive`, `nullable` and `ephemeral` control how the value is handled; more below and in
  the Secrets module.

## Setting values

You can give a variable a value in many places. When several apply, the one with the **highest
precedence** wins:

| Precedence | Source |
|---|---|
| 1 (lowest) | `default` in the variable block |
| 2 | Environment variable `TF_VAR_<name>`, such as `TF_VAR_environment=prod` |
| 3 | `terraform.tfvars` |
| 4 | `terraform.tfvars.json` |
| 5 | `*.auto.tfvars` and `*.auto.tfvars.json`, in alphabetical order of file name |
| 6 (highest) | `-var` and `-var-file` on the command line, later options overriding earlier ones |

```hcl
# terraform.tfvars — loaded automatically
environment = "staging"
```

```bash
terraform plan -var-file=prod.tfvars        # an explicitly named file
terraform plan -var environment=prod        # a single value
TF_VAR_environment=prod terraform plan      # from the environment
```

```question
id: tf-var-precedence-scenario
prompt: "`terraform.tfvars` sets `environment = \"staging\"`, the shell has `TF_VAR_environment=dev`, and you run `terraform plan -var environment=prod`. Which value does Terraform use?"
choices:
  - text: "`prod`"
    correct: true
  - text: "`staging`"
    why: "`terraform.tfvars` beats environment variables but loses to `-var`."
  - text: "`dev`"
    why: Environment variables are just above the default — the lowest of the three here.
  - text: The plan fails because the value is set more than once
    why: Setting a value in several places is normal; precedence decides.
explanation: Command-line `-var` and `-var-file` options have the highest precedence.
```

## Sensitive values

```hcl
variable "db_password" {
  type      = string
  sensitive = true
}
```

A sensitive variable shows up as `(sensitive value)` in plans and command output, and so does
anything computed from it. That keeps secrets out of terminal logs and CI output — but **only
there**. The value is still stored in plain text in the state file, and in any saved plan file.
The Secrets module shows how to keep secrets out of state entirely.

## Outputs

```hcl
output "bucket_arn" {
  description = "ARN of the data bucket."
  value       = aws_s3_bucket.data.arn
}

output "connection_string" {
  value     = "postgres://app:${var.db_password}@db.internal:5432/app"
  sensitive = true # required: the value uses a sensitive variable
}
```

Outputs are printed after `apply` and can be read later with `terraform output`
(`-json` for scripts, `-raw <name>` for a single unquoted string). When a module is used by
another, its outputs are the *only* values the caller can read. If an output's value includes a
sensitive value, Terraform refuses to plan until you mark the output `sensitive = true` too.

```question
id: tf-output-sensitive-error
prompt: An output's value is built from a variable that is marked `sensitive = true`, but the output itself is not marked sensitive. What happens?
choices:
  - text: Terraform reports an error asking you to mark the output as sensitive
    correct: true
  - text: The output prints the secret in plain text
    why: Terraform tracks sensitivity through expressions precisely to stop that.
  - text: The output is silently left out of state
  - text: The output prints `null`
explanation: "Sensitivity propagates. Mark the output `sensitive = true` (it will show as `<sensitive>`), or, if the value really is not secret, wrap it in `nonsensitive()`."
```

## Locals

Local values name an expression so you can use it in many places, and change it in one:

```hcl
locals {
  name_prefix = "app-${var.environment}"
  common_tags = {
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

resource "aws_s3_bucket" "logs" {
  bucket = "${local.name_prefix}-logs"
  tags   = local.common_tags
}
```

Locals cannot be set from outside the module, which makes them the right tool for values derived
from other values. Do not overuse them: a value that is used once and is easy to read inline is
clearer where it is used.

```card
id: c-cfg-var-output-local
front: Variable, output or local — which is which?
back: "Input variables are parameters set by the caller (`var.x`); outputs are return values the caller can read (`module.m.x`); locals are private named expressions (`local.x`)."
```

```reflect
id: r-cfg-local-vs-var
prompt: You keep writing `"${var.project}-${var.environment}"` in many resource names. Should it become a variable or a local, and why?
answer: A local. It is derived from other values and should not be set independently from outside — a variable would let a caller pass a prefix that contradicts project and environment. A local removes the repetition while keeping one source of truth.
```
