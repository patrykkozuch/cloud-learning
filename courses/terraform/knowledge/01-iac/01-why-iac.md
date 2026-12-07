---
title: From ClickOps to code
minutes: 15
objectives:
  - Explain what infrastructure as code (IaC) is
  - Describe the advantages of managing infrastructure with code
  - Place a tool in one of the five IaC categories
key_points:
  - Infrastructure as code means defining, deploying, updating and destroying infrastructure by writing and running code, so operations work gets the same practices as software
  - Manual changes produce snowflake servers, configuration drift and knowledge that lives in one person's head
  - "Benefits: self-service, speed and safety, documentation, version control, validation, reuse — and fewer 3 a.m. surprises"
  - "The five categories: ad hoc scripts, configuration management, server templating, orchestration and provisioning tools"
  - Terraform is a provisioning tool; it is often combined with server templating (Packer, Docker) and orchestration (Kubernetes)
pretest: [tf-iac-benefit, tf-iac-category-provision]
---

Picture a team that runs everything by hand. To launch a server, someone clicks through the
cloud console, copies settings from a wiki page last updated two years ago, and SSHes in to
install packages. It works — until production differs from staging in some way nobody can
explain, the one person who knows the firewall rules is on holiday, and a "small" console
change takes the site down on a Friday evening.

This is sometimes called **ClickOps**. Its symptoms are familiar: *snowflake servers* that
cannot be recreated, *configuration drift* between environments, slow and scary releases, and
operational knowledge that exists only in people's heads.

## DevOps and the shift to code

For decades, developers wrote software and a separate operations team ran it on hardware they
racked themselves. The cloud changed the economics: hardware became an API call, and the
bottleneck moved from buying servers to configuring them reliably. The **DevOps** movement is
the response — a set of practices for making software delivery faster *and* safer, often
summarised as culture, automation, measurement and sharing.

Automation is the part this course is about. The idea is simple and powerful:

> **Infrastructure as code (IaC)** means you write and run code to define, deploy, update and
> destroy your infrastructure.

Servers, networks, databases, DNS records, monitoring dashboards and even user accounts become
text files. Everything you know about managing software — version control, code review,
automated tests, reuse — now applies to operations too.

```question
id: tf-iac-definition
prompt: Which statement best describes infrastructure as code?
choices:
  - text: Defining, deploying and changing infrastructure by writing and executing code
    correct: true
  - text: Writing application code that runs on cloud infrastructure
    why: That is just software development; IaC is about the infrastructure itself.
  - text: Documenting every manual console change in a wiki
    why: Documentation of manual work still leaves the work manual and error-prone.
  - text: Using only serverless services so there is no infrastructure to manage
    why: Serverless services are infrastructure too, and they are commonly managed with IaC.
explanation: IaC treats infrastructure changes as code that can be versioned, reviewed, tested and run repeatedly.
```

## Five kinds of IaC tools

"Infrastructure as code" covers very different tools. It helps to sort them by what they
automate:

| Category | What it does | Examples |
|---|---|---|
| **Ad hoc scripts** | A script in a general-purpose language runs steps one by one | Bash, Python, PowerShell |
| **Configuration management** | Installs and configures software on *existing* servers, idempotently | Ansible, Chef, Puppet, Salt |
| **Server templating** | Builds an *image* of a server — OS, packages, config — to launch many identical copies | Packer, Docker, Vagrant |
| **Orchestration** | Runs and manages many containers or VMs: scheduling, scaling, self-healing, rollouts | Kubernetes, Nomad, Amazon ECS |
| **Provisioning** | Creates the infrastructure itself: networks, servers, databases, load balancers, DNS | Terraform, OpenTofu, CloudFormation, Pulumi |

Ad hoc scripts are the easiest to start with and the hardest to maintain: every script has
its own structure, and making them safe to re-run is left entirely to you. Purpose-built tools
give you conventions, idempotence and a shared vocabulary.

```question
id: tf-iac-category-image
prompt: Your team wants every web server to start from an identical, pre-built machine image that already contains the app and its dependencies. Which category of tool builds that image?
choices:
  - text: Server templating, for example Packer
    correct: true
  - text: Provisioning, for example Terraform
    why: Terraform can *launch* servers from an image, but it does not build the image.
  - text: Orchestration, for example Kubernetes
    why: Orchestration runs and schedules workloads; it does not bake machine images.
  - text: Configuration management, for example Ansible
    why: Ansible configures running servers. It can be used inside an image build, but the image itself is a server-templating concept.
explanation: Server templating tools capture a fully configured server as an image (an AMI, a Docker image) so every copy is identical — the basis of immutable infrastructure.
```

:::note Immutable infrastructure
Server templating enables **immutable infrastructure**: instead of changing a running server,
you build a new image and replace the server. Like an immutable variable in programming, a
deployed server never changes, so what you tested is exactly what runs.
:::

## What you gain

Writing infrastructure as code pays off in ways that compound:

- **Self-service.** Developers can deploy what they need without waiting for the one person
  who knows the magic incantations.
- **Speed and safety.** A computer runs the same steps faster than a human and never forgets
  one. Deployments become routine instead of events.
- **Documentation.** The state of your infrastructure is in source files anyone can read, not
  in a sysadmin's memory.
- **Version control.** The history of your infrastructure is in Git. When something breaks,
  `git log` shows what changed, and you can roll back by reverting the commit.
- **Validation.** Every change can be reviewed in a pull request, checked by static analysis
  and exercised by automated tests before it touches production.
- **Reuse.** Package proven patterns — a VPC, a database cluster — into modules and build on
  them instead of starting from scratch each time.
- **Happiness.** Repetitive, error-prone manual work is tedious. Automating it frees people to
  work on problems that need a human.

```card
id: c-iac-benefits
front: Name five benefits of infrastructure as code.
back: "Any five of: self-service, speed and safety, documentation, version control, validation (review and tests), reuse, and happier engineers."
```

:::exam Exam tip
Exam questions on IaC benefits reward answers about **consistency, repeatability, versioning,
reviewability and automation**. Distractors claim that IaC makes infrastructure free, removes
the need to understand the cloud, or automatically imports changes made by hand — none of that
is true.
:::

## Tools work together

The categories overlap, and real systems usually combine them. Three common pairings:

```mermaid
flowchart LR
  subgraph A [Provisioning + configuration management]
    t1[Terraform creates servers] --> a1[Ansible configures them]
  end
  subgraph B [Provisioning + server templating]
    p2[Packer builds an image] --> t2[Terraform launches servers from it]
  end
  subgraph C [Provisioning + templating + orchestration]
    d3[Docker builds app images] --> t3[Terraform creates a Kubernetes cluster]
    t3 --> k3[Kubernetes runs the containers]
  end
```

1. **Provisioning plus configuration management** — Terraform creates the servers, Ansible
   configures them. Easy to start, but servers are long-lived and mutable, so drift creeps in.
2. **Provisioning plus server templating** — Packer bakes an image, Terraform deploys servers
   from it. Immutable and predictable; image builds take a while.
3. **Provisioning, templating and orchestration** — Docker images, a Kubernetes cluster
   created by Terraform, and Kubernetes deploying the containers. Powerful, with more moving
   parts to learn.

```reflect
id: r-iac-why
prompt: Think of a manual infrastructure task you or your team repeats. What could go wrong with it today, and which IaC benefits would address that risk?
answer: "A typical answer: creating a new environment by hand takes days, steps get skipped, and environments drift apart. With IaC the same code creates every environment (speed, consistency), the code documents the setup, Git records every change, and reviews and tests catch mistakes before they reach production."
```
