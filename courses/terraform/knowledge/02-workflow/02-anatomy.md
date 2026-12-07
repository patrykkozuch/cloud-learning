---
title: Anatomy of a configuration
minutes: 20
objectives:
  - Read HCL syntax — blocks, labels, arguments, expressions and comments
  - Use the terraform, provider, resource and data blocks
  - Reference resource attributes and explain how references order the work
  - Organise a configuration into files
key_points:
  - "HCL is made of blocks (`type \"label\" \"label\" { ... }`) containing arguments (`name = expression`) and nested blocks"
  - "Every `.tf` file in a directory belongs to the same module; file names and order do not matter to Terraform"
  - "The `terraform` block pins `required_version` and `required_providers` (source and version constraint); `provider` blocks configure each provider"
  - "A resource's address is `<type>.<name>`; its attributes are referenced as `<type>.<name>.<attribute>`, and data sources as `data.<type>.<name>.<attribute>`"
  - References create implicit dependencies, which Terraform uses to build a graph and run independent operations in parallel
pretest: [tf-anatomy-dir, tf-anatomy-address]
labs: [first-resource]
---

A Terraform configuration is plain text in **HCL**, the HashiCorp Configuration Language. It is
small enough to learn in an afternoon, and once you can read it you can read any provider's
documentation.

## Blocks, arguments and expressions

HCL has two building blocks. **Blocks** have a type, zero or more labels, and a body in braces.
**Arguments** assign an expression to a name:

```hcl
# block type   label 1          label 2
resource      "aws_s3_bucket"  "logs" {
  bucket = "acme-app-logs"   # argument: name = expression

  tags = {                   # a map expression
    Team = "platform"
  }
}
```

Comments start with `#` or `//` for one line, or wrap several lines in `/* ... */`. Strings use
double quotes and can interpolate expressions with `${...}`. Blocks can nest: a block inside a
resource, such as `versioning_configuration { ... }`, configures part of that resource.

A **module** is a directory of `.tf` files. Terraform loads every `.tf` file in the directory
(not subdirectories) and treats them as one configuration — file names and order mean nothing
to it. Conventions keep things findable:

| File | Holds |
|---|---|
| `main.tf` | resources and data sources (split by topic as it grows: `network.tf`, `iam.tf`, ...) |
| `variables.tf` | input variables |
| `outputs.tf` | outputs |
| `providers.tf` or `versions.tf` | the `terraform` block and provider configuration |

```question
id: tf-anatomy-files
prompt: A directory holds `main.tf`, `network.tf` and `outputs.tf`. A resource in `main.tf` references a resource declared in `network.tf`. What does Terraform do?
choices:
  - text: It works — all `.tf` files in a directory form one module, so the reference resolves
    correct: true
  - text: It fails — references only work within one file
  - text: It works only if `network.tf` sorts before `main.tf` alphabetically
    why: Order of files does not matter; Terraform resolves references through its dependency graph.
  - text: It fails unless `main.tf` imports `network.tf`
    why: HCL has no import statement for files in the same directory.
explanation: Terraform merges every `.tf` file in the working directory into one root module.
```

## The `terraform` block

Settings for Terraform itself live in a top-level `terraform` block:

```hcl
terraform {
  required_version = ">= 1.12"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
```

- `required_version` stops other Terraform versions from running this configuration.
- `required_providers` names each provider (`aws` is its *local name*), where to get it
  (`source`, here the public registry's `hashicorp/aws`) and which versions are acceptable.
  `~> 6.0` means "6.0 or newer, but below 7.0". The Providers module covers constraints in depth.
- The same block can also hold a `backend` or `cloud` block that says where state is stored.

## Providers

A `provider` block configures a provider — typically a region, an endpoint or a profile:

```hcl
provider "aws" {
  region = "eu-west-1"
}
```

Credentials do **not** belong here. Providers read them from the environment (for AWS:
`AWS_ACCESS_KEY_ID`, a profile in `~/.aws`, single sign-on, or an IAM role when running in
AWS). That keeps secrets out of your code and lets the same code run with different identities.

## Resources

A `resource` block declares one infrastructure object. The first label is the **type**, which
starts with the provider's name (`aws_`), and the second is a **local name** you choose:

```hcl
resource "aws_s3_bucket" "logs" {
  bucket = "acme-app-logs"
}

resource "aws_s3_bucket_versioning" "logs" {
  bucket = aws_s3_bucket.logs.id # a reference to the bucket's id attribute

  versioning_configuration {
    status = "Enabled"
  }
}
```

Together they form the resource's **address**, `aws_s3_bucket.logs`, which must be unique in the
module. Arguments are what you set; **attributes** are what you can read — every argument plus
values the provider fills in, like `id` and `arn`. You reference an attribute with
`<type>.<name>.<attribute>`.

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

## Data sources

A `data` block *reads* something that already exists — an AMI, the current account, a VPC made
by another team — without managing it:

```hcl
data "aws_caller_identity" "current" {}

output "account_id" {
  value = data.aws_caller_identity.current.account_id
}
```

Data sources are referenced with a `data.` prefix: `data.<type>.<name>.<attribute>`. The
Configuration module explores them further.

## References build the graph

References are more than a convenience. Because `aws_s3_bucket_versioning.logs` references
`aws_s3_bucket.logs.id`, Terraform knows the bucket must exist first. It turns all references
into a **dependency graph**, creates resources in dependency order, runs independent ones in
parallel, and deletes in reverse order. You rarely need to state ordering yourself.

```mermaid
flowchart LR
  bucket["aws_s3_bucket.logs"] --> versioning["aws_s3_bucket_versioning.logs"]
  bucket --> output["output.bucket_arn"]
```

```card
id: c-wf-address
front: What is a resource address, and how do you reference an attribute of a data source?
back: "`<type>.<name>`, for example `aws_s3_bucket.logs`. Data sources take a `data.` prefix: `data.aws_caller_identity.current.account_id`."
```

```card
front: What does `terraform validate` check — and what does it not?
back: Syntax and internal consistency (types, references, required arguments). It does not contact providers' APIs or check that resources exist.
```

```reflect
id: r-wf-credentials
prompt: Why should provider credentials come from the environment rather than from arguments in the provider block?
answer: Credentials in code end up in Git and in everyone's copy of the repository, where they are hard to rotate and easy to leak. Reading them from the environment, a profile or an IAM role keeps secrets out of code and lets the same configuration run as different identities — a developer locally, a CI role in the pipeline.
```
