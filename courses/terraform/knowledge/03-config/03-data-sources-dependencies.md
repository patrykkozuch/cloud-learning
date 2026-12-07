---
title: Data sources and dependencies
minutes: 20
objectives:
  - Tell resources and data sources apart and choose between them
  - Build IAM policies with the `aws_iam_policy_document` data source
  - Explain implicit and explicit dependencies and when `depends_on` is needed
  - Recognise the meta-arguments that every resource accepts
key_points:
  - Resources create, update and delete objects; data sources only read information, and are read again on every plan
  - A data source whose arguments are unknown until apply is read during apply, shown as `<=` in the plan
  - "`aws_iam_policy_document` builds policy JSON in HCL, with references and validation"
  - References create implicit dependencies; `depends_on` adds an explicit one for dependencies Terraform cannot see, and should be rare
  - "Resource meta-arguments: `depends_on`, `count`, `for_each`, `provider` and `lifecycle`"
pretest: [tf-data-vs-resource, tf-depends-on-when]
labs: [fan-out]
---

Not everything in a configuration is something Terraform should own. The account ID, the latest
AMI, a VPC built by the network team, a DNS zone created years ago — you need to *read* those, not
manage them. That is the job of **data sources**.

## Resources versus data sources

| | `resource` | `data` |
|---|---|---|
| Purpose | Create, update and delete an object | Read information about something that exists |
| Lifecycle | Tracked in state; changes appear in plans | Read again on every plan; nothing to create or destroy |
| Address | `aws_s3_bucket.logs` | `data.aws_s3_bucket.logs` |
| Plan symbols | `+ ~ - -/+` | `<=` when read during apply |

```hcl
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
  azs        = slice(data.aws_availability_zones.available.names, 0, 2)
}
```

A data source's arguments are a **query**: filters, names, IDs. Its attributes are the answer.
Every provider documents its data sources next to its resources, and many resource types have a
matching data source (`aws_vpc`, `aws_s3_bucket`, `aws_iam_role`).

Data sources are usually read during `plan`. If an argument depends on a value that is only
known after apply — say, the ID of a resource created in the same run — Terraform postpones the
read until apply and shows it with `<=`.

```question
id: tf-data-or-resource
prompt: Your configuration needs the ID of a Route 53 hosted zone that the networking team created and manages with their own Terraform code. What should you write?
choices:
  - text: A `data "aws_route53_zone"` block that looks the zone up by name
    correct: true
  - text: A `resource "aws_route53_zone"` block with the same name
    why: That would create a second zone — or, if imported, two configurations would fight over one zone.
  - text: An `import` block for the zone
    why: Importing makes your configuration manage the zone, which the network team already does.
  - text: Nothing; Terraform finds the zone automatically
explanation: Read what someone else manages with a data source; manage only what you own with resources.
```

## Policies as data: `aws_iam_policy_document`

Some data sources do not call an API at all; they compute something. The most useful is
`aws_iam_policy_document`, which turns HCL into IAM policy JSON:

```hcl
data "aws_iam_policy_document" "sns_to_queue" {
  statement {
    sid       = "AllowOrdersTopic"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.billing.arn]

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_sns_topic.orders.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "billing" {
  queue_url = aws_sqs_queue.billing.id
  policy    = data.aws_iam_policy_document.sns_to_queue.json
}
```

Compared with a JSON heredoc, you get references instead of copied ARNs, syntax checking by
`terraform validate`, and stable formatting that avoids spurious diffs. `jsonencode()` of an HCL
object is a fine alternative for small policies.

## Implicit and explicit dependencies

Terraform orders operations through its **dependency graph**. Most edges come from references:
the queue policy above references the queue and the topic, so both are created first. These
**implicit dependencies** are the normal case.

Sometimes a dependency is real but invisible in the code. A classic example: an EC2 instance runs
a start-up script that reads from S3, using permissions that a separate policy attachment grants
to its role. The instance references the instance profile, not the attachment, so Terraform could
start the instance before the permission exists. `depends_on` makes the dependency explicit:

```hcl
resource "aws_instance" "app" {
  ami                  = data.aws_ami.app.id
  instance_type        = "t3.micro"
  iam_instance_profile = aws_iam_instance_profile.app.name

  depends_on = [aws_iam_role_policy_attachment.read_config]
}
```

Use `depends_on` as a last resort and leave a comment explaining why. It makes Terraform more
conservative: anything that depends on the resource waits longer, and data sources with
`depends_on` are read only during apply, so plans show more "known after apply" values.

```question
id: tf-depends-on-hidden
prompt: Which situation actually needs `depends_on`?
choices:
  - text: A Lambda function's code calls an API whose IAM permission is granted by a separate policy attachment that the function does not reference
    correct: true
  - text: A subnet that sets `vpc_id = aws_vpc.main.id`
    why: The reference already creates an implicit dependency.
  - text: Two independent buckets you want created in a particular order for neatness
    why: Independent resources should stay independent so Terraform can create them in parallel.
  - text: An output that prints a resource attribute
    why: Referencing the attribute already orders the output after the resource.
explanation: "`depends_on` is for dependencies Terraform cannot infer from references — typically permissions used at runtime."
```

## Seeing the graph

`terraform graph` prints the dependency graph in DOT format, which Graphviz can draw; newer
Terraform releases can also print Mermaid (`terraform graph -format=mermaid`). The graph explains
the order of operations — creation follows the arrows, destruction runs in reverse — and helps
you spot why a change touches more resources than you expected. A cycle, such as two security
groups that reference each other inline, is an error; break it by moving one rule into a separate
resource.

## Meta-arguments

Every `resource` block accepts a few arguments that belong to Terraform, not to the provider:

| Meta-argument | Purpose |
|---|---|
| `depends_on` | Explicit dependencies |
| `count` | Create several instances, numbered |
| `for_each` | Create one instance per key of a map or set |
| `provider` | Use a non-default provider configuration, such as `aws.eu` |
| `lifecycle` | Change how changes are made: `create_before_destroy`, `prevent_destroy`, `ignore_changes`, `replace_triggered_by`, preconditions and postconditions |

`module` blocks accept `count`, `for_each`, `depends_on` and `providers` as well. The rest of the
course covers each of them.

```card
id: c-cfg-data-plan
front: When is a data source read, and what does `<=` in a plan mean?
back: Normally during plan, on every run. If its arguments depend on values unknown until apply, Terraform reads it during apply and shows `<=` in the plan.
```

```card
front: How does Terraform decide in which order to create resources?
back: From references between them (a dependency graph), plus explicit `depends_on`. Independent resources are created in parallel.
```

```reflect
id: r-cfg-depends-on
prompt: Why is it better to rely on references than to add `depends_on` everywhere "to be safe"?
answer: References express real data flow, so Terraform can order operations correctly and run everything else in parallel. Extra depends_on edges slow applies down, defer data sources until apply (more unknown values in plans), and hide which dependencies are real. Explicit dependencies should be rare and commented.
```
