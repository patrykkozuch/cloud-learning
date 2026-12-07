---
title: terraform test
minutes: 25
objectives:
  - Write test files with run blocks, variables and assertions
  - Test validations and conditions with expect_failures
  - Use helper modules and outputs of earlier runs
  - Test without credentials using mock providers and overrides
key_points:
  - "Test files end in `.tftest.hcl` and live next to the module or in `tests/`; `terraform test` runs them"
  - "`run` blocks execute in order; `command = apply` (default) creates real infrastructure, `command = plan` only plans; `assert` blocks check the result"
  - Everything a test file creates is destroyed automatically at the end
  - "`expect_failures` turns an expected validation, condition or check failure into a pass"
  - "`mock_provider` replaces a provider with one that invents values, so tests run without credentials or API calls; `override_resource` and `override_data` fix specific values"
pretest: [tf-test-file-ext, tf-test-command-plan]
labs: [terraform-test]
---

Terraform 1.6 added a built-in test framework. Tests are written in HCL, run with
`terraform test`, and can create real infrastructure or run entirely against mocks.

## A module to test

```hcl
# main.tf
variable "name" {
  type = string

  validation {
    condition     = can(regex("^[a-z0-9-]{3,40}$", var.name))
    error_message = "name must be 3-40 lowercase letters, digits or hyphens."
  }
}

variable "versioned" {
  type    = bool
  default = true
}

resource "aws_s3_bucket" "this" {
  bucket = var.name
}

resource "aws_s3_bucket_versioning" "this" {
  count  = var.versioned ? 1 : 0
  bucket = aws_s3_bucket.this.id

  versioning_configuration {
    status = "Enabled"
  }
}

output "arn" {
  value = aws_s3_bucket.this.arn
}

output "versioned" {
  value = length(aws_s3_bucket_versioning.this) == 1
}
```

## Test files and run blocks

Test files end in **`.tftest.hcl`** and live in the module's folder or in a `tests/` folder.
Each contains **run** blocks, executed in order:

```hcl
# tests/bucket.tftest.hcl
variables {
  name = "unit-bucket"
}

run "versioned_by_default" {
  command = plan

  assert {
    condition     = length(aws_s3_bucket_versioning.this) == 1
    error_message = "Versioning should be on by default."
  }
}

run "can_turn_versioning_off" {
  command = plan

  variables {
    versioned = false
  }

  assert {
    condition     = length(aws_s3_bucket_versioning.this) == 0
    error_message = "Versioning should be off when versioned = false."
  }
}
```

- `variables` at file level apply to every run; a run's own `variables` block overrides them.
- `command = apply` is the default: the run **creates real infrastructure**. `command = plan`
  only plans — fast and free, but values that are `(known after apply)` cannot be asserted.
- `assert` blocks can reference the module's resources, data sources, outputs and variables.
  A run passes when all its assertions are true.
- Runs share state within a file: a second apply run updates what the first one created. At the
  end of the file, Terraform **destroys everything** the file created, in reverse order.

Run them:

```bash
terraform init      # tests use the same providers and modules
terraform test
```

```text
tests/bucket.tftest.hcl... in progress
  run "versioned_by_default"... pass
  run "can_turn_versioning_off"... pass
tests/bucket.tftest.hcl... tearing down
tests/bucket.tftest.hcl... pass

Success! 2 passed, 0 failed.
```

Useful options: `-filter=tests/bucket.tftest.hcl` runs one file, `-verbose` prints each plan or
state, and `-junit-xml=results.xml` writes a report for CI systems.

## Testing failures

Good tests also check that bad input is rejected. `expect_failures` lists the checkable objects
that are expected to fail — variables (their validation), resources and outputs (their
conditions), and check blocks:

```hcl
run "rejects_bad_names" {
  command = plan

  variables {
    name = "Bad_Name"
  }

  expect_failures = [var.name]
}
```

The run passes only if the validation of `var.name` fails. If it unexpectedly passes, the test
fails.

```question
id: tf-expect-failures-pass
prompt: "A run block sets `expect_failures = [var.environment]` and passes `environment = \"qa\"`. The variable's validation accepts only dev and prod. What is the test result?"
choices:
  - text: The run passes, because the expected validation failure happened
    correct: true
  - text: The run fails, because the validation failed
    why: expect_failures turns the expected failure into a pass.
  - text: The run is skipped
  - text: Terraform reports a warning and creates the resources
explanation: If the validation had accepted "qa", the run would fail instead.
```

## Helper modules and earlier runs

A run can execute a **different module** instead of the one under test — handy for setup, such as
generating a unique name, or for verification, such as an `http` data source that calls a
deployed endpoint. Later runs can use its outputs as `run.<name>.<output>`:

```hcl
# tests/integration.tftest.hcl
provider "aws" {
  region = "us-east-1"
}

run "setup" {
  module {
    source = "./tests/setup" # creates random_pet.suffix, outputs name = "test-<pet>"
  }
}

run "creates_bucket" {
  variables {
    name = run.setup.name
  }

  assert {
    condition     = aws_s3_bucket.this.bucket == run.setup.name
    error_message = "The bucket should use the name it was given."
  }

  assert {
    condition     = output.versioned
    error_message = "The bucket should be versioned."
  }
}
```

This is a real **integration test**: it creates a bucket in AWS, checks it and destroys it. The
random name keeps parallel runs from colliding. Test files can configure providers with ordinary
`provider` blocks, as here.

## Mocks: tests without a cloud

Real tests need credentials, time and money. For logic — counts, names, conditions — a **mock
provider** is enough. It accepts every resource, makes no API calls and invents values for
computed attributes:

```hcl
# tests/unit.tftest.hcl
mock_provider "aws" {
  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::mocked"
    }
  }
}

variables {
  name = "unit-bucket"
}

run "returns_the_arn" {
  # command = apply is fine: nothing real is created

  assert {
    condition     = output.arn == "arn:aws:s3:::mocked"
    error_message = "Unexpected ARN ${output.arn}."
  }
}
```

- `mock_provider` replaces the provider for the whole file. Without `defaults`, generated values
  are random strings — unless you set them, do not assert on their exact content.
- `override_resource`, `override_data` and `override_module` set the values of **one** specific
  resource, data source or module call, in a file or in a single run — with a real provider too.
- Mocked and overridden values appear at apply time; to use them in a `command = plan` run, add
  `override_during = plan`.

Mocks test **your** logic, not AWS's behaviour: a mocked apply happily "creates" a bucket with an
invalid name. Combine fast mocked tests for every commit with a few real integration tests.

```question
id: tf-mock-provider-what
prompt: What does `mock_provider "aws" {}` in a test file do?
choices:
  - text: Replaces the AWS provider for that file with one that makes no API calls and generates fake values for computed attributes
    correct: true
  - text: Records real API responses and replays them later
    why: Terraform's mocks do not record anything; they generate values.
  - text: Runs the AWS provider against a local emulator
  - text: Skips every run that uses AWS resources
explanation: Tests then need no credentials and create nothing, so they are fast and free — and prove nothing about AWS itself.
```

```card
id: c-test-run-block
front: What can a `run` block in a `.tftest.hcl` file contain?
back: "`command` (apply or plan), `variables`, `assert` blocks, `expect_failures`, a `module` block to run a helper module, `override_*` blocks, and `providers`. Later runs can read `run.<name>.<output>`."
```

```reflect
id: r-test-mock-vs-real
prompt: For a module that creates an SQS queue with an optional dead-letter queue, which behaviours would you test with mocks and which with a real apply?
answer: "With mocks or command = plan: that the dead-letter queue exists only when enabled, that names and tags follow the convention, that the redrive policy points at the DLQ, and that invalid inputs are rejected with expect_failures. With a real apply in a sandbox or emulator: that AWS accepts the configuration (valid names, a redrive policy that actually works), and ideally that a message that fails processing really ends up in the dead-letter queue."
```
