---
title: How providers work
minutes: 20
objectives:
  - Describe the split between Terraform core and provider plugins
  - Declare providers in required_providers with source addresses and constraints
  - Explain what the dependency lock file records and how to update it
  - Configure a provider and install providers from caches and mirrors
key_points:
  - "Terraform core reads configuration, builds the graph and manages state; **providers** are separate plugins that translate resources into API calls"
  - "A source address is `[HOSTNAME/]NAMESPACE/TYPE` — `hashicorp/aws` means `registry.terraform.io/hashicorp/aws`; providers outside the `hashicorp` namespace must be declared in `required_providers`"
  - "Registry providers are official (HashiCorp), partner (third-party companies) or community"
  - "`.terraform.lock.hcl` records each provider's selected version and checksums; commit it, and update it with `terraform init -upgrade`"
  - "`required_version` constrains the Terraform CLI version; provider `version` constraints are best kept loose in modules and tighter in root modules"
pretest: [tf-provider-source-address, tf-lockfile-contents]
---

Terraform itself knows nothing about AWS, Azure or GitHub. It is split in two:

- **Terraform core** — the `terraform` binary — reads the configuration, builds the dependency
  graph, compares configuration with state and decides what to do.
- **Providers** are plugins, separate programs that core starts and talks to over RPC. Each one
  knows a set of resource and data source types and how to create, read, update and delete them
  through some API.

```mermaid
flowchart LR
  cfg[Configuration] --> core[Terraform core]
  core <--> state[(State)]
  core <-- RPC --> aws[AWS provider] --> awsapi[AWS APIs]
  core <-- RPC --> gh[GitHub provider] --> ghapi[GitHub API]
```

Because the plugin interface is public, anyone can write a provider, and there are thousands —
for clouds, SaaS products, databases, DNS and even utilities that call no API at all, such as
`random`, `tls`, `local`, `http`, `time` and `archive`.

## Declaring providers

Every configuration should say which providers it needs:

```hcl
terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.0"
    }
  }
}
```

- The key (`aws`, `cloudflare`) is the **local name** used in this module — in `provider "aws"`
  blocks and as the prefix of resource types (`aws_s3_bucket`).
- `source` is the **source address**: `[HOSTNAME/]NAMESPACE/TYPE`. The hostname defaults to the
  public registry, so `hashicorp/aws` is short for `registry.terraform.io/hashicorp/aws`. Private
  registries use their own hostname, such as `app.terraform.io/acme/internal`.
- `version` is a constraint, with the same operators as for modules (`~>`, `>=`, …).
- `required_version` constrains the version of Terraform itself.

If you use a resource type without declaring its provider, Terraform guesses
`hashicorp/<prefix>`. That works for `aws_*` but fails for providers that live in another
namespace, such as `cloudflare/cloudflare` — another reason to always declare them.

### Provider tiers

The registry marks who maintains a provider:

| Tier | Maintained by |
|---|---|
| **Official** | HashiCorp (namespace `hashicorp`) — aws, azurerm, google, kubernetes, random… |
| **Partner** | Technology companies, for their own products, reviewed by HashiCorp — cloudflare, datadog, mongodbatlas… |
| **Community** | Individuals and community groups |

## Installing providers and the lock file

`terraform init` finds a version that satisfies every constraint — from the root module and all
child modules — downloads it into `.terraform/providers`, and records its choice in the
**dependency lock file**, `.terraform.lock.hcl`:

```hcl
provider "registry.terraform.io/hashicorp/aws" {
  version     = "6.75.0"
  constraints = "~> 6.0"
  hashes = [
    "h1:/FPftqWq3R9DtdAAJ4i5E9xT6H8i1VIrvueU4alm0EY=",
    "zh:0a1b…",
  ]
}
```

- **Commit the lock file.** Everyone — and every pipeline — then gets exactly the same provider
  version, and the checksums guarantee the package was not tampered with.
- The next `init` reuses the locked version, even if a newer one matches the constraint. To move
  to newer versions within the constraints, run `terraform init -upgrade` and commit the updated
  file.
- The checksums cover the platforms that have run init. If the team uses macOS laptops and Linux
  CI, add every platform at once with
  `terraform providers lock -platform=darwin_arm64 -platform=linux_amd64`.
- The lock file covers **providers only**, not modules.

Useful commands: `terraform providers` shows which module requires which provider, and
`terraform version` lists the installed provider versions.

```question
id: tf-lockfile-upgrade
prompt: "The lock file pins the AWS provider at 6.20.0, the constraint is `~> 6.0`, and 6.75.0 has been released. What does `terraform init` install?"
choices:
  - text: 6.20.0, the locked version, until you run `terraform init -upgrade`
    correct: true
  - text: 6.75.0, the newest version that matches the constraint
    why: That is what init -upgrade would choose. Plain init respects the lock file.
  - text: It fails, because the lock file is out of date
  - text: 7.0.0, if it exists
    why: "`~> 6.0` excludes 7.x."
explanation: The lock file makes installs repeatable. Upgrading is an explicit, reviewable change.
```

## Configuring a provider

A `provider` block configures the provider: which region, which account, which endpoint. Its
arguments are documented by each provider:

```hcl
provider "aws" {
  region = "eu-west-1"

  default_tags {
    tags = {
      ManagedBy = "terraform"
      Team      = "platform"
    }
  }
}
```

`default_tags` is an AWS provider feature that adds tags to every resource it creates. Many
arguments can also come from the environment (`AWS_REGION`, `AWS_PROFILE`), and credentials should
always come from outside the code, as the Secrets module explained. A provider block without
arguments is optional: if a resource needs a provider that has no block, Terraform uses an empty
default configuration.

## Caches and mirrors

Downloading the same large provider into every working directory wastes time and space. Two CLI
settings help, configured in the CLI configuration file (`~/.terraformrc`, or `terraform.rc` on
Windows):

- A **plugin cache** — `plugin_cache_dir`, or the `TF_PLUGIN_CACHE_DIR` environment variable —
  shares downloaded providers between working directories.
- A **mirror** — set up with `terraform providers mirror DIR` and a `provider_installation` block —
  installs providers from a local folder or an internal server, for networks without internet
  access.

```question
id: tf-provider-namespace
prompt: "A configuration uses `cloudflare_dns_record` resources but has no `required_providers` entry for Cloudflare. What happens at `terraform init`?"
choices:
  - text: Terraform looks for `hashicorp/cloudflare`, which does not exist, and init fails
    correct: true
  - text: Terraform searches the registry and installs the most popular Cloudflare provider
  - text: Terraform installs `cloudflare/cloudflare` automatically from the resource prefix
    why: Without a declaration, Terraform assumes the `hashicorp` namespace.
  - text: Init succeeds, and plan fails later
explanation: "Declare `cloudflare = { source = \"cloudflare/cloudflare\" }` in `required_providers`."
```

```card
id: c-prov-source
front: What does the source address `hashicorp/aws` expand to?
back: "`registry.terraform.io/hashicorp/aws` — hostname, namespace and type. The hostname defaults to the public Terraform Registry."
```

```reflect
id: r-prov-lockfile
prompt: A teammate deletes `.terraform.lock.hcl` because it causes merge conflicts. What risks does that create, and what should the team do instead?
answer: "Without the lock file, each init picks the newest provider version that matches the constraints, so laptops and CI can run different versions and a new release can change behaviour without anyone reviewing it; the checksums that protect against tampered packages are lost too. Keep the file committed, upgrade deliberately with `terraform init -upgrade` in a dedicated change, and use `terraform providers lock` with every platform the team uses."
```
