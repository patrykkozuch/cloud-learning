---
title: Multiple regions, accounts and providers
minutes: 25
objectives:
  - Configure several copies of one provider with aliases and select one per resource
  - Pass provider configurations into modules, including modules that need several
  - Deploy to several AWS accounts by assuming roles
  - Decide when to combine regions, accounts or providers in one configuration and when to split
key_points:
  - "An `alias` creates an additional configuration of a provider; resources choose it with `provider = aws.<alias>`"
  - Child modules inherit the default (unaliased) configurations automatically; aliased ones must be passed with `providers = { … }`
  - "A module that needs several configurations of one provider declares them with `configuration_aliases`"
  - "AWS provider v6 also accepts a `region` argument on most resources — an alternative to aliases for several regions in one account"
  - "For several accounts, give each alias its own `assume_role`"
  - Aliases are useful for tightly coupled resources, but separate configurations per region or account limit the blast radius
pretest: [tf-provider-alias-ref, tf-module-pass-provider]
labs: [multi-region]
---

So far every configuration used one provider block: one region, one account. Real systems spread
out — a replica in a second region, a production account separate from staging, DNS in
Cloudflare and servers in AWS.

## Several regions with aliases

A second `provider` block for the same provider needs an **alias**:

```hcl
provider "aws" {
  region = "us-east-1"           # the default configuration
}

provider "aws" {
  alias  = "eu"
  region = "eu-west-1"
}
```

Resources and data sources use the default configuration unless they ask for another one with the
`provider` meta-argument:

```hcl
resource "aws_ssm_parameter" "us" {
  name  = "/app/greeting"
  type  = "String"
  value = "hello"
}

resource "aws_ssm_parameter" "eu" {
  provider = aws.eu
  name     = "/app/greeting"
  type     = "String"
  value    = "hello"
}

data "aws_region" "eu" {
  provider = aws.eu
}
```

A classic case: CloudFront only accepts TLS certificates from ACM in **us-east-1**, so a
configuration in `eu-west-1` creates its certificate with `provider = aws.us_east_1`.

:::note AWS provider v6: a region per resource
Since version 6, most AWS resources also accept a `region` argument, so several regions **in one
account** no longer need aliases: `region = "eu-west-1"` on the resource is enough. Aliases remain
the general Terraform mechanism — for other providers, other accounts and other settings.
:::

```question
id: tf-alias-default
prompt: "A configuration has `provider \"aws\" { region = \"us-east-1\" }` and `provider \"aws\" { alias = \"eu\"  region = \"eu-west-1\" }`. A resource has no `provider` argument. Where is it created?"
choices:
  - text: In us-east-1, with the default (unaliased) configuration
    correct: true
  - text: In eu-west-1, because the alias was declared last
  - text: In both regions
    why: Each resource uses exactly one provider configuration.
  - text: Validation fails until the resource chooses a provider
explanation: Resources use the default configuration of their provider unless `provider = aws.<alias>` says otherwise.
```

## Providers and modules

Child modules automatically **inherit** the default configuration of each provider. Aliased
configurations are not inherited — pass them explicitly:

```hcl
module "replica" {
  source = "./modules/bucket"

  providers = {
    aws = aws.eu    # inside the module, "aws" now means the eu configuration
  }
}
```

A module that needs **two** configurations of the same provider — a replicated bucket, say —
declares the names it expects with `configuration_aliases`:

```hcl
# modules/replicated-param/main.tf
terraform {
  required_providers {
    aws = {
      source                = "hashicorp/aws"
      version               = ">= 6.0"
      configuration_aliases = [aws.primary, aws.replica]
    }
  }
}

resource "aws_ssm_parameter" "primary" {
  provider = aws.primary
  name     = var.name
  type     = "String"
  value    = var.value
}

resource "aws_ssm_parameter" "replica" {
  provider = aws.replica
  name     = var.name
  type     = "String"
  value    = var.value
}
```

The caller maps its configurations onto those names:

```hcl
module "greeting" {
  source = "./modules/replicated-param"

  providers = {
    aws.primary = aws
    aws.replica = aws.eu
  }

  name  = "/app/greeting"
  value = "hello"
}
```

This is why reusable modules should not contain `provider` blocks: the caller decides which
regions and accounts the module's resources go to.

## Several accounts

Large organisations use many AWS accounts — per environment, per team — so a mistake in one
cannot touch the others. One identity can deploy into several accounts by assuming a role in each:

```hcl
provider "aws" {
  region = "eu-west-1"
  alias  = "prod"

  assume_role {
    role_arn = "arn:aws:iam::222222222222:role/terraform-deployer"
  }
}

provider "aws" {
  region = "eu-west-1"
  alias  = "shared"

  assume_role {
    role_arn = "arn:aws:iam::333333333333:role/terraform-deployer"
  }
}
```

Typical uses are cross-account wiring, such as a DNS delegation from a shared account or a VPC
peering connection, where both sides must be created together. `allowed_account_ids` in a provider
block is a useful safety net: the plan fails if the credentials point at any other account.

## Several different providers

Mixing providers is normal: AWS for servers, Cloudflare for DNS, `random` for names, `tls` for
keys. Be careful when one provider's **configuration** depends on another provider's resources —
for example a Kubernetes provider configured with the endpoint of an EKS cluster created in the
same configuration. Terraform must configure providers before planning, but the cluster's
endpoint is unknown until it exists, which leads to confusing plans and errors. Create the
cluster in one configuration and deploy into it from another.

## When to split instead

Aliases make it easy to put a lot in one configuration — and that brings back the problems of the
State module: a huge blast radius, slow plans and one lock for everything. A failing region or
account can also block every plan, because Terraform refreshes resources everywhere. Keep
resources together when they really belong together (a certificate and the CloudFront
distribution that uses it, both sides of a peering connection). Otherwise, prefer a separate root
module per region and account, built from the same modules.

```question
id: tf-config-aliases-purpose
prompt: What does `configuration_aliases = [aws.primary, aws.replica]` in a module's `required_providers` do?
choices:
  - text: Declares that the module expects two configurations of the AWS provider, which the caller must pass with `providers`
    correct: true
  - text: Creates two provider configurations inside the module
    why: It declares names only; the configurations come from the caller.
  - text: Makes the module deploy to two random regions
  - text: Renames the provider for the whole configuration
explanation: "The caller maps them: `providers = { aws.primary = aws, aws.replica = aws.eu }`."
```

```card
id: c-prov-alias
front: How do you use a second configuration of a provider?
back: "Declare it with `alias = \"name\"` in another provider block, then select it with `provider = aws.name` on resources and data sources, or pass it to modules with `providers = { aws = aws.name }`."
```

```reflect
id: r-prov-split
prompt: A team wants one configuration that manages identical stacks in three regions and two accounts using six provider aliases. What would you recommend?
answer: "Build the stack as a module, and deploy it from a separate root module (with its own state) for each region and account, or at least for each account. That keeps the blast radius and lock contention small, lets one region fail or be changed without blocking the others, and keeps plans fast. Aliases in one configuration are worth it only for resources that must be created together, such as cross-region replication or cross-account peering."
```
