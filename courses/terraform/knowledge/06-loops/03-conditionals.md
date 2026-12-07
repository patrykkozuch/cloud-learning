---
title: Conditionals
minutes: 20
objectives:
  - Choose values with the conditional expression and omit arguments with null
  - Create a resource or module only when a condition holds, and refer to it safely
  - Implement if-else between two resources
  - Make nested blocks and individual for_each items optional
key_points:
  - "`condition ? a : b` picks a value; both results must have compatible types"
  - "Setting an argument to `null` is the same as leaving it out, so `cond ? value : null` makes an argument optional"
  - "`count = var.enabled ? 1 : 0` makes a resource or module optional; read it with `one(resource[*].attr)`, which returns null when it does not exist"
  - "For if-else, give two resources opposite conditions and pick the result with `one(concat(...))`"
  - "A dynamic block with `for_each = cond ? [1] : []` makes a nested block optional; an `if` clause in a for expression drops individual items"
pretest: [tf-conditional-count, tf-null-argument]
labs: [dynamic-rules]
---

HCL has no `if` statement either. Instead, conditions are built from the **conditional
expression** together with the loops you have just learned.

## The conditional expression

```hcl
instance_type = var.environment == "prod" ? "m7g.large" : "t4g.small"
```

`condition ? true_value : false_value` works anywhere a value does. Both results must be of
compatible types: `cond ? "a" : 1` converts the number to a string, but `cond ? ["a"] : {}` fails
with "Inconsistent conditional result types".

### null: leave the argument out

Setting an argument to `null` is the same as not writing it, so the provider default applies.
That makes individual arguments optional:

```hcl
resource "aws_sqs_queue" "this" {
  name                      = var.name
  message_retention_seconds = var.retention_seconds # null: the AWS default, 4 days
  kms_master_key_id         = var.encrypt ? "alias/aws/sqs" : null
}
```

## Optional resources with count

`count` of 0 creates nothing, so a boolean variable can switch a resource — or a whole module —
on and off:

```hcl
variable "enable_autoscaling" {
  description = "Scale the cluster out during business hours"
  type        = bool
}

resource "aws_autoscaling_schedule" "scale_out_in_morning" {
  count = var.enable_autoscaling ? 1 : 0

  scheduled_action_name  = "${var.cluster_name}-scale-out-in-morning"
  autoscaling_group_name = aws_autoscaling_group.web.name
  min_size               = 2
  max_size               = 10
  desired_capacity       = 10
  recurrence             = "0 9 * * *"
}
```

Production sets `enable_autoscaling = true`, staging `false`. The resource is now a list with zero
or one element, and a reference such as `aws_autoscaling_schedule.scale_out_in_morning[0].arn`
fails when it is off. Use `one()`, which returns the only element, or `null` for an empty list:

```hcl
output "schedule_arn" {
  value = one(aws_autoscaling_schedule.scale_out_in_morning[*].arn)
}
```

The same works for modules — `count = var.environment == "prod" ? 1 : 0` on a monitoring module
deploys it to production only.

```question
id: tf-one-function
prompt: "`aws_cloudwatch_log_group.audit` has `count = var.audit ? 1 : 0`. Which output works whether or not the log group exists?"
choices:
  - text: "`one(aws_cloudwatch_log_group.audit[*].arn)`"
    correct: true
  - text: "`aws_cloudwatch_log_group.audit[0].arn`"
    why: With `audit = false` there is no element 0, so the reference is an error.
  - text: "`aws_cloudwatch_log_group.audit.arn`"
    why: A resource with count is a list; you need an index or a splat.
  - text: "`lookup(aws_cloudwatch_log_group.audit, \"arn\")`"
explanation: "`one()` returns the single element of a list, or null when the list is empty (and fails if there are more)."
```

### if-else

To choose between two resources, give them opposite conditions:

```hcl
resource "aws_iam_user_policy_attachment" "full_access" {
  count      = var.give_full_access ? 1 : 0
  user       = aws_iam_user.neo.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchFullAccess"
}

resource "aws_iam_user_policy_attachment" "read_only" {
  count      = var.give_full_access ? 0 : 1
  user       = aws_iam_user.neo.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchReadOnlyAccess"
}

output "neo_policy_arn" {
  value = one(concat(
    aws_iam_user_policy_attachment.full_access[*].policy_arn,
    aws_iam_user_policy_attachment.read_only[*].policy_arn,
  ))
}
```

Exactly one of the two lists has an element, so `concat()` joins them into a one-element list
and `one()` unwraps it.

## Optional nested blocks

A dynamic block with zero items generates nothing. Loop over a one-element list to switch a nested
block on, or over the optional object itself:

```hcl
variable "logging" {
  type = object({
    bucket = string
    prefix = optional(string, "logs/")
  })
  default = null
}

resource "aws_lb" "web" {
  name = var.cluster_name
  # ...

  dynamic "access_logs" {
    for_each = var.logging == null ? [] : [var.logging]

    content {
      bucket  = access_logs.value.bucket
      prefix  = access_logs.value.prefix
      enabled = true
    }
  }
}
```

## Optional items in for_each

To create only some items of a collection, filter it with an `if` clause:

```hcl
variable "queues" {
  type = map(object({
    dead_letter = optional(bool, false)
  }))
}

resource "aws_sqs_queue" "dlq" {
  for_each = { for name, q in var.queues : name => q if q.dead_letter }
  name     = "${each.key}-dlq"
}
```

Queues with `dead_letter = true` get a dead-letter queue, addressed `aws_sqs_queue.dlq["orders"]`;
the others get none. In the main queue, look one up with `try()` or a conditional on the same flag.

## Conditions must be known at plan time

Like any count or for_each, the condition must be known during plan. `count = var.enabled ? 1 : 0`
is fine. A condition on an attribute that only exists after apply — the ID of a resource created
in the same run — fails with "Invalid count argument". Base conditions on variables, locals and
data that already exists.

```question
id: tf-optional-block
prompt: "An `aws_lb` should get an `access_logs` block only when `var.log_bucket` is not null. How do you write that?"
choices:
  - text: "A `dynamic \"access_logs\"` block with `for_each = var.log_bucket == null ? [] : [var.log_bucket]`"
    correct: true
  - text: "`count = var.log_bucket == null ? 0 : 1` inside the `access_logs` block"
    why: "Nested blocks do not accept count. Only resources, data sources and modules do."
  - text: "`access_logs = var.log_bucket == null ? null : { … }`"
    why: "`access_logs` is a block, not an argument, so it cannot be assigned a value."
  - text: Write two `aws_lb` resources with opposite conditions
    why: That works, but duplicates the whole load balancer to toggle one block.
explanation: A dynamic block with zero items generates nothing, so an empty list switches the block off.
```

```card
id: c-loop-conditional-patterns
front: What are Terraform's patterns for "if"?
back: "Value: `cond ? a : b`. Optional argument: `cond ? value : null`. Optional resource or module: `count = cond ? 1 : 0` (read with `one(x[*].attr)`). Optional nested block: dynamic block over `cond ? [1] : []`. Optional items: `{for k, v in m : k => v if cond}`."
```

```reflect
id: r-loop-conditional
prompt: A module should create a CloudWatch alarm in production only, and production's dashboards need the alarm's ARN. Sketch the code and explain how you avoid errors in staging.
answer: "Add `variable \"enable_alarm\" { type = bool }`, set `count = var.enable_alarm ? 1 : 0` on the alarm, and output `one(aws_cloudwatch_metric_alarm.this[*].arn)`. In staging the count is 0, the splat gives an empty list, and one() returns null instead of failing on a missing index. Callers can test the output for null."
```
