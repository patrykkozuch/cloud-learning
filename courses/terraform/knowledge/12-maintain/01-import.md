---
title: Importing existing infrastructure
minutes: 25
objectives:
  - Import a resource with an import block and review the import in a plan
  - Find the right import ID or identity for a resource type
  - Generate configuration for imported resources and clean it up
  - Import many resources with for_each and discover them with terraform query
key_points:
  - "Import attaches an existing object to a resource address in state; it never creates or changes the object"
  - "An `import` block (Terraform 1.5+) names the address (`to`) and the object (`id`, or `identity` for providers that support resource identity); the plan shows `will be imported`"
  - The resource block must match the real object, or the plan proposes changes right after the import
  - "`terraform plan -generate-config-out=FILE` writes resource blocks for imports that have none — review and tidy them before committing"
  - "The older `terraform import ADDRESS ID` command changes state immediately, without a plan"
  - "`terraform query` (1.14+) lists existing resources with `list` blocks and can generate import blocks for all of them"
pretest: [tf-import-what, tf-import-block-parts]
labs: [import-existing]
---

Few teams start with Terraform on day one. There are resources somebody created in the console,
resources from scripts, resources another tool used to manage. **Importing** brings them under
Terraform's control without recreating them.

## The import block

Suppose a bucket named `acme-legacy-reports` was created by hand. Write a resource block for it,
and an `import` block that tells Terraform which real object belongs to that address:

```hcl
import {
  to = aws_s3_bucket.reports
  id = "acme-legacy-reports"
}

resource "aws_s3_bucket" "reports" {
  bucket = "acme-legacy-reports"
}
```

Then plan as usual:

```text
  # aws_s3_bucket.reports will be imported
    resource "aws_s3_bucket" "reports" {
        bucket = "acme-legacy-reports"
        id     = "acme-legacy-reports"
        # (12 unchanged attributes hidden)
    }

Plan: 1 to import, 0 to add, 0 to change, 0 to destroy.
```

`terraform apply` records the bucket in state. Nothing in AWS changes. From then on, the bucket is
managed like any other resource; the import block can stay (it does nothing once the address is in
state) or be deleted.

Two things to get right:

- **The ID.** Each resource type defines what its import ID is: the bucket name for
  `aws_s3_bucket`, the `sg-…` ID for a security group, the role name for an IAM role, the
  parameter name for an SSM parameter, the queue URL for an SQS queue. The "Import" section at the
  bottom of each resource's documentation says which.
- **The configuration.** After import, the resource block must describe the object as it really
  is. If the code says something different — a missing tag, another setting — the same plan
  that imports the object also proposes to change it. Aim for a plan that says
  `0 to change`.

### Identities instead of IDs

Since Terraform 1.12, providers can define a **resource identity**: a set of named attributes that
identify an object, instead of one provider-specific string. Where a resource supports it, an import
block can use `identity` instead of `id`:

```hcl
import {
  to = aws_ssm_parameter.db_host
  identity = {
    name = "/legacy/db-host"
  }
}
```

Identities are easier to read and to generate, and can include the region or account.

```question
id: tf-import-plan-changes
prompt: You import a bucket that has a `team = "data"` tag in AWS, but the resource block has no tags. What does the plan show?
choices:
  - text: The import, plus an in-place update that removes the tag
    correct: true
  - text: Only the import — Terraform copies the tag into the configuration
    why: Terraform never edits your configuration.
  - text: The import fails until the configuration matches
  - text: A replacement of the bucket
    why: Tags can be changed in place.
explanation: Make the resource block match reality before applying, and aim for an import plan with no other changes.
```

## Generating configuration

Writing resource blocks for objects with dozens of settings is tedious. If an import block's `to`
address has **no** resource block yet, Terraform can write one:

```bash
terraform plan -generate-config-out=generated.tf
```

Terraform reads each object and writes its attributes to `generated.tf`. The feature is still
marked experimental, and the result needs work: it lists every attribute, including computed ones
that cannot be set and defaults you do not care about, and sometimes arguments that conflict with
each other — so the first plan may show errors. Treat the file as a draft: remove what is not
needed, replace hard-coded IDs with references and variables, then move the blocks into your
normal files.

## Importing many resources

An import block accepts `for_each`, so one block can import a whole set:

```hcl
locals {
  legacy_buckets = {
    reports = "acme-legacy-reports"
    exports = "acme-legacy-exports"
  }
}

import {
  for_each = local.legacy_buckets
  to       = aws_s3_bucket.legacy[each.key]
  id       = each.value
}

resource "aws_s3_bucket" "legacy" {
  for_each = local.legacy_buckets
  bucket   = each.value
}
```

The collection must be known during plan — a local or variable, not the resource being imported.
(Configuration generation does not work for resources with `for_each`; write those blocks by hand.)

### Finding what to import: terraform query

Which resources are not managed by Terraform at all? Terraform 1.14 added **list resources** and
the `terraform query` command to search for them. In a `.tfquery.hcl` file, a `list` block asks a
provider for all objects of a type:

```hcl
# search.tfquery.hcl
list "aws_ssm_parameter" "all" {
  provider = aws
}
```

```text
$ terraform query
list.aws_ssm_parameter.all   account_id=111111111111,name=/legacy/db-host,region=eu-west-1        /legacy/db-host
list.aws_ssm_parameter.all   account_id=111111111111,name=/legacy/feature-flag,region=eu-west-1   /legacy/feature-flag
```

`terraform query -generate-config-out=found.tf` then writes an `import` block and a resource block
for every result — a starting point for importing an account's worth of hand-made resources.

## The terraform import command

Before import blocks, the only way was a command:

```bash
terraform import aws_s3_bucket.reports acme-legacy-reports
```

It still works, but it writes to state **immediately** — no plan, no review — handles one resource
at a time, and leaves no trace in the code. Import blocks go through review, show up in the plan,
work in pipelines and HCP Terraform, and can be applied to every environment the same way.

```card
id: c-maint-import-steps
front: What are the steps to import an existing resource with an import block?
back: "Find its import ID (or identity) in the resource docs; add `import { to = ADDRESS  id = \"…\" }` and a matching resource block (or generate one with `-generate-config-out`); plan until it shows only the import; apply."
```

```reflect
id: r-maint-import
prompt: A colleague imports twenty resources with the terraform import command on their laptop. What risks does that carry compared with import blocks?
answer: "The command writes to the shared state at once, without a plan or review, so mistakes (a wrong address or ID) land directly in state. Nothing in the repository records what was imported, other environments cannot repeat it, and if the resource blocks do not match reality the next plan surprises everyone with changes. Import blocks are reviewed in a pull request, show up in the plan with any accompanying changes, and apply through the normal pipeline."
```
