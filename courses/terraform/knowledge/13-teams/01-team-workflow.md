---
title: A workflow for infrastructure code
minutes: 20
objectives:
  - Make the case for infrastructure as code and adopt it step by step
  - Compare the workflows for application code and infrastructure code
  - Explain why the main branch should match what is deployed
  - Promote versioned changes from one environment to the next
key_points:
  - Adopt IaC incrementally — start with one painful problem, show results, and give people time to learn
  - "Infrastructure changes follow the same steps as application changes — version control, local testing, review, automated tests, release, deploy — with real infrastructure at every step"
  - "The main branch of the live repository should match what is deployed: no long-lived environment branches, no changes outside Terraform"
  - "Promote the same versioned code through environments: dev, then staging, then production"
pretest: [tf-team-main-branch, tf-team-env-branches]
---

Terraform on one laptop is a tool. Terraform in a team is a practice: shared code, shared state,
reviews, pipelines and agreements about who changes what, when.

## Adopting infrastructure as code

Moving a team from console clicks and scripts to Terraform is a change in how people work, and it
has costs: learning time, new tooling, a period where some things are slower. A few things help:

- **Sell outcomes, not tools.** Nobody cares about HCL; they care about fewer outages, faster
  environments and passing audits. Tie the work to a problem the team or the business feels.
- **Go incremental.** Pick one painful area — say, the environment that takes a week to set up — and
  automate it. A visible win buys support for the next step. A "big bang" migration of everything
  rarely finishes.
- **Give people time to learn.** If the team never learns Terraform properly, the first incident
  gets fixed by hand in the console, the code drifts from reality, and trust in it collapses.

## The workflow

Infrastructure changes follow the same steps as application changes, with a twist at each one:

| Step | Application code | Infrastructure code |
|---|---|---|
| Version control | One repo, feature branches | A **modules** repository and a **live** repository (or folders in one); state never in Git |
| Run locally | `localhost` | Deploy to a personal **sandbox account** |
| Make changes | Edit, rerun tests | Edit, `plan`, `apply` in the sandbox |
| Review | Pull request | Pull request **with the plan output** |
| Automated tests | Unit tests in CI | Static analysis, plan tests, tests that deploy into test accounts |
| Release | Build an artifact, tag a version | Tag the modules repository (`v1.4.0`) |
| Deploy | Roll out the artifact | `apply` the new version in each environment, with promotion |

A few practices deserve emphasis.

### The main branch is what is deployed

The **main branch of the live repository should be an exact picture of what is deployed**. Look at
the code, and you know what is running. Two habits break that:

- **Changes outside Terraform.** Every console fix makes the code lie. Agree that changes go
  through code; when an emergency forces a manual change, follow it with a pull request that
  brings the code back in line.
- **Long-lived branches per environment** (`dev`, `staging`, `prod`). They diverge, merges become
  painful, and nobody knows which branch matches reality. Use **one main branch**, with short-lived
  feature branches, and represent environments as **folders**, not branches or CLI workspaces.

### Review the plan, not just the code

A small diff in code can mean a big change in infrastructure — `# forces replacement` on a
database. Reviewers should see the plan next to the code. Pipelines can post it to the pull
request automatically (next lesson).

### Coding guidelines

Agree on conventions and enforce them automatically where possible:

- `terraform fmt` everywhere, checked in CI (`terraform fmt -check -recursive`).
- File layout: `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf` (or `terraform.tf`) in every
  module; one folder per environment and component in the live repository.
- Naming: lowercase with underscores for Terraform names, a common prefix and tags for real
  resources.
- Documentation: descriptions on every variable and output, a README per module.

### Promotion

Deploy the **same versioned code** to each environment in turn — dev, then staging, then
production — changing only the module version each time. Problems show up before production, and
production gets exactly what was tested.

```hcl
# live/stage/services/orders/main.tf     → ref=v1.5.0  (testing the new version)
# live/prod/services/orders/main.tf      → ref=v1.4.0  (unchanged until stage looks good)
module "orders" {
  source = "github.com/acme/modules//services/ecs-app?ref=v1.5.0"
}
```

Tools such as Terragrunt can reduce the repetition between environment folders, but the principle
stays the same.

```question
id: tf-team-hotfix
prompt: During an incident, an engineer adds a firewall rule in the console. The incident is over. What should happen now?
choices:
  - text: Open a pull request that adds the rule to the Terraform code (or deliberately removes it), so code and reality match again
    correct: true
  - text: Nothing — the next apply will keep the rule
    why: The next apply will remove it, because it is not in the code.
  - text: Add the rule to ignore_changes so Terraform never touches it
    why: That hides the problem and leaves the code lying about the system.
  - text: Run `terraform apply -refresh-only` and close the incident
    why: The state then includes the rule, but the code still does not.
explanation: The live repository's main branch should always describe what is deployed.
```

```card
id: c-team-golden-rule
front: What is the "golden rule" for a live infrastructure repository?
back: The main branch is an exact picture of what is deployed — no long-lived environment branches, and no changes outside Terraform that are not brought back into code.
```

```reflect
id: r-team-adoption
prompt: Your manager asks why the team should spend a quarter moving to Terraform. Make the case in a few sentences, and propose a first step.
answer: "Infrastructure as code turns environments into reviewed, versioned, repeatable code: new environments in hours instead of weeks, fewer outages from manual mistakes, an audit trail for every change, and the ability to rebuild after a disaster. Start with one painful, contained area — for example, the test environment that takes days to set up — automate it in a few weeks, and measure the time saved before expanding."
```
