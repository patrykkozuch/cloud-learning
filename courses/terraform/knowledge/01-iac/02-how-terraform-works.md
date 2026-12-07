---
title: How Terraform works and how it compares
minutes: 20
objectives:
  - Describe Terraform's architecture — core, providers and state
  - Contrast declarative and procedural tools, mutable and immutable infrastructure
  - Explain how Terraform supports multi-cloud and service-agnostic workflows
  - Know the main alternatives and Terraform's licensing situation
key_points:
  - Terraform core reads your configuration and state, builds a dependency graph and calls provider plugins, which talk to the APIs of clouds and services
  - Terraform is declarative — you describe the end state and it works out the steps — whereas procedural tools run the steps you write, in order
  - Terraform is a masterless, agentless provisioning tool that encourages immutable infrastructure
  - One workflow and one language work across thousands of providers, but code is not portable between clouds — each provider has its own resources
  - Since 1.6 Terraform uses the Business Source License; OpenTofu is the open-source fork of the last MPL-licensed version
pretest: [tf-iac-providers-role, tf-iac-agentless]
---

Terraform is a single binary, written in Go, that turns text files into API calls. You
describe the infrastructure you want in **HCL** (HashiCorp Configuration Language); Terraform
works out what has to be created, changed or deleted to get there, shows you that **plan**, and
then makes the changes.

## The moving parts

```mermaid
flowchart LR
  cfg[".tf files<br/>(desired state)"] --> core
  state[("State<br/>(what exists)")] <--> core
  core["Terraform core<br/>graph, plan, apply"] --> aws["aws provider"] --> awsapi[AWS APIs]
  core --> gh["github provider"] --> ghapi[GitHub API]
  core --> dd["datadog provider"] --> ddapi[Datadog API]
```

- **Terraform core** parses configuration, reads the **state** (its record of what it manages),
  builds a dependency graph and decides what to do.
- **Providers** are plugins that know one API — AWS, Azure, Google Cloud, Kubernetes, GitHub,
  Cloudflare, Datadog and thousands more. Core asks a provider to create, read, update or delete
  a resource; the provider makes the API calls. Providers are versioned and released separately
  from Terraform itself.
- **State** maps each resource in your code to a real object. You will study it in depth in
  the State module.

Nothing has to be installed on the servers Terraform manages, and no central server is needed:
the binary on your laptop or CI runner talks to the cloud's API directly.

## Declarative versus procedural

Suppose you run 10 servers and want 15. A **procedural** tool runs the steps you wrote. Here is
a script in the style of a configuration-management playbook:

```yaml
# Procedural: "launch 10 servers" — run it again and you have 20.
- name: Launch web servers
  cloud_instance:
    image: ami-0abc1234
    count: 10
```

To get from 10 to 15 you write a *new* step that launches 5 more, and you need to know the
history of every previous run to get the arithmetic right. A **declarative** tool takes the end
state instead:

```hcl
# Declarative: "there should be 15 servers" — Terraform adds the missing 5.
resource "aws_instance" "web" {
  count         = 15
  ami           = "ami-0abc1234"
  instance_type = "t3.micro"
}
```

Terraform compares 15 with the 10 recorded in state and plans to add five. Run it again and
nothing happens. Your code always describes *what exists*, which makes it easy to read and safe
to re-run. The price is that declarative languages have less direct control flow; Terraform
makes up for it with expressions, `count`, `for_each` and modules, as you will see later.

```question
id: tf-declarative-scale
prompt: A Terraform configuration declares `count = 10` for a group of servers and has been applied. You change it to `count = 15` and apply again. What happens?
choices:
  - text: Terraform creates 5 more servers, so 15 exist
    correct: true
  - text: Terraform creates 15 more servers, so 25 exist
    why: That is how a procedural script that "launches N servers" behaves when re-run.
  - text: Terraform destroys all 10 servers and creates 15 new ones
    why: Increasing `count` adds instances; existing ones are kept.
  - text: Nothing — you must run `terraform destroy` first
explanation: Terraform is declarative. It compares the desired state (15) with the recorded state (10) and plans only the difference.
```

## Other trade-offs

When teams compare IaC tools, a handful of dimensions come up again and again:

| Dimension | One end | Other end | Terraform |
|---|---|---|---|
| Purpose | Configuration management (configure servers) | Provisioning (create infrastructure) | Provisioning |
| Infrastructure style | Mutable (change servers in place) | Immutable (replace with new versions) | Encourages immutable |
| Language | Procedural steps | Declarative end state | Declarative |
| Language kind | General-purpose language (Python, TypeScript, Go) | Domain-specific language | DSL (HCL) |
| Architecture | Master server holds state and runs changes | Masterless | Masterless |
| On the managed servers | Agent software installed | Agentless | Agentless |

None of these ends is "right". A general-purpose language, as in **Pulumi** or the **AWS CDK**,
gives you loops, classes and unit-test frameworks, at the cost of more ways to write
complicated code. A DSL is more constrained and easier to read for people who are not
programmers. Mutable infrastructure is quicker to change; immutable infrastructure is more
predictable.

```card
id: c-iac-mutable
front: Mutable versus immutable infrastructure?
back: Mutable infrastructure changes servers in place (drift accumulates over time). Immutable infrastructure replaces them with new, fully built versions, so every server matches a tested image.
```

## Terraform and its neighbours

- **AWS CloudFormation** and **Azure Resource Manager / Bicep** are declarative provisioning
  tools from the clouds themselves: tightly integrated, but each covers only its own cloud.
  (Google Cloud's Infrastructure Manager, by contrast, runs Terraform for you as a managed
  service.)
- **Pulumi** and the **AWS CDK** let you write infrastructure in general-purpose languages.
  (The CDK synthesises CloudFormation templates.)
- **Ansible**, **Chef** and **Puppet** are primarily configuration-management tools, though
  they can call cloud APIs.
- **OpenTofu** is a fork of Terraform. In 2023 HashiCorp moved Terraform from the open-source
  Mozilla Public License to the **Business Source License (BUSL 1.1)**, starting with version
  1.6. Community members forked the last MPL-licensed version, and the fork became OpenTofu,
  hosted by the Linux Foundation. The two remain largely compatible at the language level, but
  have diverged since. IBM acquired HashiCorp in 2025.

:::note What the license change means for you
BUSL allows nearly all everyday use — running Terraform to manage your own infrastructure,
at work or anywhere else. Its restrictions target companies that build a *competing commercial
product* on Terraform's code. The exam, and this course, use HashiCorp Terraform.
:::

## Multi-cloud and service-agnostic

Terraform's biggest strength is that the **workflow is the same everywhere**: write HCL, run
`plan`, review, run `apply`. With one tool you can create a VPC in AWS, a DNS record in
Cloudflare, a repository in GitHub and an alert in Datadog — even in a single configuration,
with values flowing between them:

```hcl
resource "aws_lb" "web" {
  name               = "web"
  load_balancer_type = "application"
  subnets            = var.subnet_ids
}

resource "cloudflare_dns_record" "www" {
  zone_id = var.zone_id
  name    = "www"
  type    = "CNAME"
  content = aws_lb.web.dns_name # an AWS value feeds a Cloudflare resource
  ttl     = 300
}
```

What multi-cloud does **not** mean is portable code. `aws_instance` and
`google_compute_instance` are different resources with different arguments; moving a workload
between clouds still means rewriting its configuration. You keep the skills, the workflow and
the tooling, not the code.

```question
id: tf-multicloud-portable
prompt: Your company uses AWS today and may move some workloads to Google Cloud. What does Terraform offer for that move?
choices:
  - text: The same language, workflow and tooling for both clouds, though the resources must be rewritten for Google Cloud's provider
    correct: true
  - text: Change the provider from `aws` to `google` and the same resources deploy on Google Cloud
    why: Resources are provider-specific; `aws_instance` has no meaning to the Google provider.
  - text: A built-in converter that translates AWS resources into Google Cloud resources
    why: Terraform has no such converter.
  - text: Nothing — Terraform supports only one cloud per organisation
    why: Terraform supports thousands of providers, and one configuration can use several.
explanation: Terraform is cloud-agnostic in workflow and language, not in resource definitions.
```

```reflect
id: r-iac-declarative
prompt: Why is it easier to review a declarative configuration than a procedural script when you want to know what is deployed right now?
answer: A declarative configuration describes the current desired end state, so reading the file tells you what exists. With a procedural script you have to know every script that has run before, and in what order, to work out the current state.
```
