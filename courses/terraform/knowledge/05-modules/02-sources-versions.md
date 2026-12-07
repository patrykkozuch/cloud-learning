---
title: Module sources, versions and registries
minutes: 20
objectives:
  - Load modules from local paths, Git repositories and registries
  - Pin module versions and promote a new version from staging to production
  - Read version constraints and upgrade within them
  - Evaluate public modules and publish your own to a registry
key_points:
  - "`source` can be a local path, a registry address (`NAMESPACE/NAME/PROVIDER`), a Git or GitHub URL, an archive over HTTP, or a bucket in S3 or GCS"
  - "The `version` argument works only for registry modules; for Git sources pin a tag or commit with `?ref=`"
  - "`source` and `version` must be known during init: literal values, or const variables in recent Terraform versions"
  - "`terraform init` picks the newest version allowed by the constraint, and keeps it until you run `terraform init -upgrade`; the dependency lock file records providers, not modules"
  - "Versioned modules let staging test a new version while production keeps the old one"
  - "Public registry modules come from public GitHub repositories named `terraform-<PROVIDER>-<NAME>`, tagged with semantic versions"
pretest: [tf-module-version-arg, tf-module-scope]
labs: [module-challenge]
---

So far the module lived next to the code that called it. That has a catch: change the module and
**every** environment picks up the change on its next apply — production included. You want to
try a change in staging first, and promote it to production only when it works. For that the
module needs **versions**, and it needs to live somewhere it can be versioned.

## Module sources

The `source` argument tells `terraform init` where to get the module:

| Source | Example |
|---|---|
| Local path | `./modules/queue`, `../modules/queue` |
| Terraform Registry | `terraform-aws-modules/vpc/aws` |
| Private registry | `app.terraform.io/acme/vpc/aws` |
| GitHub | `github.com/acme/modules//services/webserver-cluster?ref=v0.3.0` |
| Any Git repository | `git::https://example.com/modules.git?ref=v1.2.0`, `git::ssh://git@github.com/acme/modules.git` |
| HTTP archive | `https://example.com/modules/vpc.zip` |
| S3 or GCS | `s3::https://s3.eu-west-1.amazonaws.com/acme-modules/vpc.zip`, `gcs::https://…` |

Two details in the GitHub example:

- A **double slash** separates the repository from a subfolder inside it: everything before `//`
  is downloaded, then Terraform uses the folder after it.
- `?ref=` selects a Git reference — a tag, a branch or a commit SHA. Tags (`v0.3.0`) are the usual
  choice; a branch moves, so the "same" code changes under you.

Local paths start with `./` or `../`. Anything else is treated as a registry address or a URL, so
`modules/queue` without the `./` is not a local path.

```question
id: tf-module-subdir
prompt: "What does `//` mean in `github.com/acme/infra//modules/vpc?ref=v1.4.0`?"
choices:
  - text: Download the repository, then use the module in its `modules/vpc` folder
    correct: true
  - text: It is a typo; Terraform reads it as a single slash
  - text: Download only the `modules/vpc` folder from GitHub, skipping the rest
    why: The whole repository (at that ref) is downloaded; `//` only selects the subfolder.
  - text: It marks `modules/vpc` as a nested registry module
explanation: The double slash separates the package to download from the path within it.
```

## Versioning modules

Put the modules in their own Git repository and tag releases with **semantic versions** —
`MAJOR.MINOR.PATCH`, where a major bump means a breaking change, minor a new backwards-compatible
feature, and patch a fix:

```bash
git tag -a "v0.0.2" -m "Add scheduled scaling outputs"
git push --follow-tags
```

Each environment then pins the version it runs:

```hcl
# live/stage/services/webserver-cluster/main.tf
module "webserver_cluster" {
  source = "github.com/acme/modules//services/webserver-cluster?ref=v0.0.2"
  # ...
}

# live/prod/services/webserver-cluster/main.tf
module "webserver_cluster" {
  source = "github.com/acme/modules//services/webserver-cluster?ref=v0.0.1"
  # ...
}
```

Staging tests `v0.0.2` while production keeps running `v0.0.1`. When staging is happy, change
production's ref, run `terraform init` and apply. Every change to production is now a reviewed
one-line diff.

### The `version` argument

Registry modules — public or private — take a separate `version` argument with a **version
constraint**:

```hcl
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 6.0"

  name = "main"
  cidr = "10.0.0.0/16"
}
```

`version` only works for registry sources. For Git, HTTP and local sources the version is part of
the source itself (`?ref=`), or there is none.

| Constraint | Allows |
|---|---|
| `= 1.2.0` or `1.2.0` | Exactly 1.2.0 |
| `>= 1.2.0` | 1.2.0 or anything newer |
| `>= 1.2.0, < 2.0.0` | Both conditions: from 1.2.0 up to, not including, 2.0.0 |
| `~> 1.2.0` | 1.2.0 and newer patch releases: `>= 1.2.0, < 1.3.0` |
| `~> 1.2` | 1.2 and newer minor releases: `>= 1.2.0, < 2.0.0` |
| `!= 1.2.3` | Anything except 1.2.3 |

`~>`, the **pessimistic constraint operator**, allows only the rightmost version component to
increase. The same syntax constrains providers (`required_providers`) and Terraform itself
(`required_version`).

`terraform init` installs the newest version allowed by the constraint and then keeps it. To move
to a newer version that the constraint allows, run `terraform init -upgrade`. Note that the
**dependency lock file** (`.terraform.lock.hcl`) records exact **provider** versions only — not
module versions. If you need repeatable module installs, pin an exact version or a Git tag.

```question
id: tf-pessimistic-operator
prompt: "A module block has `version = \"~> 2.3.0\"`. Which version can `terraform init -upgrade` install?"
choices:
  - text: "2.3.9"
    correct: true
  - text: "2.4.0"
    why: "`~> 2.3.0` only lets the last component — the patch — increase."
  - text: "3.0.0"
  - text: "2.2.9"
    why: Versions below 2.3.0 are excluded.
explanation: "`~> 2.3.0` means `>= 2.3.0, < 2.4.0`. Compare `~> 2.3`, which means `>= 2.3.0, < 3.0.0`."
```

### Why `source` cannot be a normal variable

Modules are installed during `terraform init`, before Terraform evaluates variables, resources or
data sources. So `source` and `version` must be known at init time: literal strings, or — in
recent Terraform versions — variables declared with `const = true`, whose values are fixed at
init:

```hcl
variable "cluster_module_ref" {
  type    = string
  const   = true
  default = "v0.0.2"
}

module "webserver_cluster" {
  source = "github.com/acme/modules//services/webserver-cluster?ref=${var.cluster_module_ref}"
}
```

A const variable is set like any other (default, `-var`, tfvars), and `terraform init` accepts
`-var` and `-var-file` for that purpose. Change its value later and the next plan stops with
"Module source has changed" until you run init again. Older Terraform versions reject any
variable in `source`; on those, keep sources literal.

## Registries

The public **Terraform Registry** (`registry.terraform.io`) hosts thousands of modules, such as
`terraform-aws-modules/vpc/aws` (address format `NAMESPACE/NAME/PROVIDER`). Modules from
HashiCorp's partners carry a **partner** badge. Before you depend on a public module:

- Read its code — you are running it with your credentials.
- Check maintenance: recent releases, open issues, how widely it is used.
- Pin a version, and upgrade deliberately.

To **publish** a module to the public registry:

1. Host it in a **public GitHub repository** named `terraform-<PROVIDER>-<NAME>`, for example
   `terraform-aws-webserver-cluster`.
2. Follow the **standard module structure**: `main.tf`, `variables.tf` and `outputs.tf` in the
   root, a `README.md`, a license, `examples/` for usage examples and `modules/` for nested
   submodules.
3. Tag releases with semantic versions (`v1.0.0`).
4. Sign in to the registry with GitHub and publish; new tags become new versions automatically.

The registry builds documentation — inputs, outputs, resources — from the code. Organisations
share internal modules through a **private registry**, such as the one in HCP Terraform, using
addresses like `app.terraform.io/acme/vpc/aws`.

## Designing good modules

- **Small and composable.** A module that does one thing — a VPC, a cluster, a database — is easier
  to understand, test and reuse than a module that deploys a whole application.
- **A clear interface.** Typed, described, validated variables with sensible defaults; outputs for
  everything a caller might need. Add `nullable = false` where `null` makes no sense.
- **Evolve carefully.** Renaming or removing an input is a breaking change for every caller.
  Recent Terraform versions let you mark an input with `deprecated = "Use X instead."`, which warns
  callers that still set it, so you can remove it in the next major version.
- **No provider configuration** inside, as the previous lesson explained.

```question
id: tf-module-promote
prompt: Staging and production call the same module from a Git repository. How do you test a module change in staging without affecting production?
choices:
  - text: Tag the change as a new version, point staging's `?ref=` at the new tag and leave production on the old one
    correct: true
  - text: Use `-target` on staging's resources
    why: "`-target` limits one run; it does not keep production on old code."
  - text: Use a CLI workspace for the test
  - text: Commit the change to the main branch, which both environments use
    why: Then production gets the change on its next apply, tested or not.
explanation: Versioned modules let each environment choose when to upgrade.
```

```card
id: c-mod-sources
front: Name five kinds of module sources.
back: "Local path (`./`, `../`), Terraform Registry (`NAMESPACE/NAME/PROVIDER`), private registry (`HOST/NAMESPACE/NAME/PROVIDER`), Git/GitHub (`?ref=` for a tag or commit), HTTP archives, S3 and GCS buckets."
```

```reflect
id: r-mod-versions
prompt: Your team has one module repository and two environments. Describe how a module change travels from a pull request to production.
answer: "Review and merge the change in the modules repository and tag a release with a semantic version. Update staging's module source (`?ref=` or `version`) to the new tag, run init and apply, and test. If it works, make the same one-line change in production and apply. If not, staging can go back to the old tag, and production was never affected."
```
