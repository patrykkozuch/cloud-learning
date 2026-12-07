---
title: Production-grade infrastructure
minutes: 20
objectives:
  - Explain why production-grade infrastructure takes longer than expected
  - Walk through a production-readiness checklist
  - Design modules that are small, composable, testable and versioned
key_points:
  - Getting something running is the easy part; security, monitoring, backups, scaling and documentation are where the time goes
  - "A checklist makes the hidden work visible: provisioning, configuration, deployment, availability, scalability, performance, networking, security, metrics, logs, backups, cost, documentation and tests"
  - Small modules that do one thing are easier to understand, review, test and reuse than one large module
  - Composable modules take everything as inputs and return everything useful as outputs, so they can be combined like functions
  - "Production code pins versions — Terraform with `required_version`, providers with constraints plus the lock file, modules with tags or exact versions"
pretest: [tf-prod-small-modules, tf-prod-pinning]
---

You can launch a database with Terraform in an afternoon. Making it **production-grade** — so that
your company can bet on it — takes much longer, and teams consistently underestimate by how much.
Experience across the industry suggests weeks for a single managed service, and months for a
self-managed, stateful distributed system or a whole platform.

## Why it takes so long

- **The field is young.** Tools and practices change every year, and few people have done it all
  before.
- **Yak shaving.** To fix the deployment you need a newer provider, which needs a newer Terraform,
  which breaks a module, which… — each step reasonable, the whole far from where you started.
- **The checklist is long.** Most of the work is invisible in a demo.

## The production-readiness checklist

| Area | Examples of what is needed |
|---|---|
| Provisioning | The resources themselves: servers, databases, load balancers, queues |
| Configuration | Settings, configuration files, secrets reaching the software safely |
| Deployment | Rolling out new versions without downtime; rollback |
| High availability | Several availability zones, health checks, no single points of failure |
| Scalability | Scaling out and in with load |
| Performance | Right-sized instances, caching, load testing |
| Networking | Private subnets, routing, DNS, TLS certificates |
| Security | Encryption in transit and at rest, least-privilege IAM, firewalls, patching |
| Metrics | Dashboards and alerts for availability, latency and errors |
| Logs | Centralised, searchable, retained for as long as needed |
| Data backup | Automatic backups, tested restores, copies in another region |
| Cost | Right-sizing, budgets, cleaning up unused resources |
| Documentation | How it works, how to run it, what to do when it breaks |
| Tests | Automated tests for the infrastructure code |

Walk through it before you estimate, and you will find most of the work up front instead of in
production.

## Production-grade modules

### Small

It is tempting to write one module that deploys a whole environment — network, databases, every
service. Such a "god module" is slow to plan, hard to review (who reads a 3,000-line diff?), hard
to test, and dangerous: every change touches everything. Build **small modules that do one thing**
— a VPC, a database, a cluster — and combine them.

### Composable

Small modules are only useful if they fit together. Design them like functions:

- Take everything they need as **inputs** — IDs, names, settings — rather than looking things up
  in hidden ways or hard-coding them.
- Return everything a caller could need as **outputs**.
- Avoid side effects outside the module.

Then a root module wires them together:

```hcl
module "network" {
  source = "github.com/acme/modules//networking/vpc?ref=v1.4.0"
  name   = "prod"
  cidr   = "10.0.0.0/16"
}

module "db" {
  source     = "github.com/acme/modules//data-stores/postgres?ref=v2.1.0"
  name       = "orders"
  subnet_ids = module.network.private_subnet_ids
}

module "app" {
  source       = "github.com/acme/modules//services/ecs-app?ref=v3.0.2"
  name         = "orders"
  subnet_ids   = module.network.private_subnet_ids
  db_endpoint  = module.db.endpoint
  db_secret_id = module.db.secret_id
}
```

### Testable

Every module should come with an `examples/` folder showing how to call it, and automated tests
that deploy those examples. The Testing module shows how with `terraform test`.

### Versioned

Production must not change because someone pushed to a shared branch. Pin everything:

```hcl
terraform {
  required_version = ">= 1.11, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
```

- **Terraform:** `required_version`, plus a version manager (such as tfenv or mise) so everyone runs
  the same CLI.
- **Providers:** constraints, and the committed lock file for exact versions.
- **Modules:** Git tags or exact registry versions, promoted from staging to production.

A typical repository layout puts these together:

```text
modules/
  networking/vpc/          main.tf variables.tf outputs.tf README.md
  data-stores/postgres/
  services/ecs-app/
examples/
  ecs-app/                 # a small root module that calls modules/services/ecs-app
tests/
  ecs_app.tftest.hcl
```

```question
id: tf-prod-god-module
prompt: A team keeps networking, databases and twelve services in one root module and one state. Plans take 15 minutes and reviews are superficial. What is the best first step?
choices:
  - text: Split it into small modules deployed from separate root modules, each with its own state
    correct: true
  - text: Run every plan with `-refresh=false`
    why: Faster, but it hides drift and does nothing for reviews or blast radius.
  - text: Move everything into one large reusable module
    why: That changes where the code lives, not how much one change touches.
  - text: Use `-target` for every change
    why: Targeting is for exceptional situations, and it leaves the rest of the configuration unchecked.
explanation: Small modules and separate states shorten plans, shrink diffs and limit the blast radius.
```

```card
id: c-prod-module-traits
front: What makes a module production-grade?
back: Small (one job), composable (everything in via inputs, everything useful out via outputs, no hidden side effects), testable (examples and automated tests) and versioned (tags, pinned Terraform and providers).
```

```reflect
id: r-prod-checklist
prompt: Pick a service your team runs. Go through the production-readiness checklist and list the three items most likely to be missing.
answer: "Typical gaps: tested backups and restores (backups exist, nobody has tried restoring), metrics and alerts on what users experience rather than on CPU, documentation for incidents, automated tests for the infrastructure code, and least-privilege IAM. Naming them up front turns them into planned work instead of surprises."
```
