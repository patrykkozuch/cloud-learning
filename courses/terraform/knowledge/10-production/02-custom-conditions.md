---
title: Custom conditions
minutes: 25
domain: config
objectives:
  - Validate input variables, including against other variables
  - Check assumptions with preconditions and guarantees with postconditions
  - Monitor infrastructure with check blocks
  - Choose the right kind of condition and write useful error messages
key_points:
  - "`validation` blocks in variables reject bad input early; conditions can refer to other variables"
  - "`precondition` blocks (in a resource's or data source's `lifecycle`, or in an output) check assumptions before Terraform acts"
  - "`postcondition` blocks check the result after Terraform reads or changes an object, using `self`"
  - "`check` blocks assert things about the whole system; a failed check is a warning and does not stop the run"
  - "Failed validations, preconditions and postconditions are errors that stop the plan or apply"
pretest: [tf-validation-block, tf-check-block-failure]
labs: [custom-conditions]
---

Types catch some mistakes: a string where a number belongs. Many others pass type checks — an
instance type that does not exist, a CIDR block that overlaps another, a bucket name too long for
S3. Terraform has four kinds of **custom conditions** to catch them with a clear message.

## Input validation

A `validation` block inside a variable checks the value as soon as it is known:

```hcl
variable "environment" {
  type = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be dev, staging or prod."
  }
}

variable "instance_count" {
  type = number

  validation {
    condition     = var.instance_count >= 1 && var.instance_count <= 10
    error_message = "instance_count must be between 1 and 10."
  }
}
```

A variable can have several validation blocks. The condition must refer to the variable and
evaluate to `true` or `false`. Functions such as `can()` turn errors into booleans —
`can(regex("^[a-z0-9-]+$", var.name))` — and since Terraform 1.9 a condition may also refer to
other variables:

```hcl
variable "max_size" {
  type = number

  validation {
    condition     = var.max_size >= var.min_size
    error_message = "max_size must be greater than or equal to min_size."
  }
}
```

```text
Error: Invalid value for variable

  on main.tf line 12:
  │ var.max_size is 0
  │ var.min_size is 1

max_size must be greater than or equal to min_size.
```

## Preconditions and postconditions

Validation can only look at input. **Preconditions** and **postconditions** check things that
depend on other objects. They live in the `lifecycle` block of resources and data sources:

```hcl
data "aws_ami" "app" {
  most_recent = true
  owners      = ["self"]

  filter {
    name   = "name"
    values = ["app-*"]
  }
}

resource "aws_instance" "app" {
  ami           = data.aws_ami.app.id
  instance_type = var.instance_type

  lifecycle {
    precondition {
      condition     = data.aws_ami.app.architecture == "arm64"
      error_message = "The app image must be built for arm64 to run on ${var.instance_type}."
    }

    postcondition {
      condition     = self.public_ip == ""
      error_message = "App servers must not have a public IP address."
    }
  }
}
```

- A **precondition** checks an **assumption** before Terraform plans or applies the object. If it
  fails, nothing is changed.
- A **postcondition** checks a **guarantee** after Terraform has read or created the object, and
  refers to the object as `self`. If it fails, Terraform stops before changing anything that
  depends on it. When the values are already known during plan, it is checked then too.

Outputs can have **preconditions** too — a module can refuse to return a value that would break
its callers:

```hcl
output "api_url" {
  value = "https://${aws_lb.api.dns_name}"

  precondition {
    condition     = aws_lb.api.internal == false
    error_message = "The API load balancer must be internet-facing."
  }
}
```

```question
id: tf-pre-or-post
prompt: A module should fail if the subnet it was given is not in the VPC it was given. The subnet is read with a data source. Where does that check belong?
choices:
  - text: A postcondition on the `aws_subnet` data source, comparing `self.vpc_id` with `var.vpc_id`
    correct: true
  - text: A validation block on `var.subnet_id`
    why: A validation can only see input values; whether the subnet belongs to the VPC needs data from AWS.
  - text: A check block, so it fails the apply
    why: A failed check is only a warning.
  - text: A precondition on an output
    why: That would only fail once the value is returned, after resources were already planned with the wrong subnet.
explanation: A postcondition on the data source fails as soon as the data is read, before any resource uses it.
```

## check blocks

The last kind is different. A `check` block — added in Terraform 1.5 — asserts something about the
infrastructure as a whole, outside the lifecycle of any one resource, and a failure is a
**warning**, not an error:

```hcl
check "app_health" {
  data "http" "health" {
    url = "https://${aws_lb.app.dns_name}/health"
  }

  assert {
    condition     = data.http.health.status_code == 200
    error_message = "The app's health check returned ${data.http.health.status_code}."
  }
}
```

The `data` block inside the check is a **scoped data source**: it is read only for this check, and
if it fails, that too is only a warning. Checks run at the end of every plan and apply. Use them to
monitor what Terraform cannot guarantee — a site that answers, a certificate that is not about to
expire — without blocking deployments. In HCP Terraform, health assessments run checks on a
schedule and report failures. (When `terraform test` runs a configuration, a failing check counts
as a test failure.)

## Which one, when?

| Condition | Where | Checks | When it fails |
|---|---|---|---|
| `validation` | variable | The variable's value (and other variables) | Error, before anything is planned |
| `precondition` | resource or data source lifecycle, output | Assumptions about other objects | Error, before the object is changed or returned |
| `postcondition` | resource or data source lifecycle | The object itself, as `self` | Error, after the object is read or changed; dependents are not changed |
| `check` | top level | Anything | Warning; the run continues |

Write error messages for the person who will read them at 2 a.m.: say what is wrong, what was
expected, and if possible how to fix it. They can include values, as in the AMI example above.

```card
id: c-cond-kinds
front: What are Terraform's four kinds of custom conditions?
back: "Variable `validation` blocks, `precondition` and `postcondition` blocks (in lifecycle blocks and, for preconditions, outputs), and top-level `check` blocks with `assert`."
```

```reflect
id: r-cond-design
prompt: Choose a module you know. Name one validation, one precondition, one postcondition and one check you would add, and say why each is the right kind.
answer: "For a web cluster module: a validation that max_size is at least min_size (input only); a precondition that the AMI from a data source matches the instance type's architecture (an assumption about another object); a postcondition that the load balancer is internet-facing or internal as requested (a guarantee about the created object, via self); and a check that the health endpoint returns 200 (monitoring the system as a whole, without blocking deployments)."
```
