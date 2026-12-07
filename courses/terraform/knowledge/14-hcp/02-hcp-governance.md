---
title: Collaboration and governance in HCP Terraform
minutes: 20
objectives:
  - Control who can do what with teams and permissions
  - Enforce rules with Sentinel and OPA policies and their enforcement levels
  - Extend runs with run tasks and estimate costs
  - Share modules and providers through the private registry and offer no-code provisioning
  - Detect drift and failing checks with health assessments
key_points:
  - "Teams get permissions on the organization, on projects and on workspaces — from read and plan up to write and admin"
  - "Policy sets (Sentinel or OPA) check every run; Sentinel enforcement levels are advisory, soft-mandatory (overridable) and hard-mandatory"
  - "Run tasks send run data to external tools — security scanners, cost tools — at stages such as pre-plan, post-plan and pre-apply"
  - The private registry shares modules and providers inside the organization; no-code modules let people deploy approved modules without writing code
  - Health assessments detect drift and re-evaluate check blocks on a schedule
  - "Audit trails record every run and change; Explorer gives an inventory of workspaces, providers, modules and versions"
pretest: [tf-hcp-sentinel-levels, tf-hcp-private-registry]
---

Running Terraform for a whole organisation is mostly a question of control: who may change what,
which rules every change must follow, and how to know when reality and code have drifted apart.

## Teams and permissions

Users belong to **teams**, and teams get permissions at three levels:

- **Organization** — for example, managing policies, VCS connections or all projects.
- **Project** — access to every workspace in a project, present and future.
- **Workspace** — fixed roles such as **read** (see runs and state), **plan** (queue plans),
  **write** (approve and apply runs, edit variables) and **admin** (settings, permissions, deletion),
  or custom combinations.

A common setup: developers have plan access to production and write access to staging; only the
platform team can approve production applies. Organizations can enforce single sign-on, and an
audit trail records changes and runs.

## Policy as code

Policies are checked on every run, between plan and apply, against the plan, the configuration and
the state. HCP Terraform supports two languages:

- **Sentinel**, HashiCorp's policy language.
- **Open Policy Agent (OPA)**, with policies written in Rego.

Policies are grouped into **policy sets**, applied to the whole organization or to chosen projects
and workspaces. Each Sentinel policy has an **enforcement level**:

| Level | When the policy fails |
|---|---|
| **advisory** | A warning is shown; the run continues |
| **soft-mandatory** | The run stops, but a user with permission can **override** it |
| **hard-mandatory** | The run stops; no override is possible |

OPA policies are either advisory or mandatory. A Sentinel policy might look like this:

```text
import "tfplan/v2" as tfplan

allowed_types = ["t3.micro", "t3.small"]

instances = filter tfplan.resource_changes as _, rc {
  rc.type is "aws_instance" and rc.change.actions contains "create"
}

main = rule {
  all instances as _, i {
    i.change.after.instance_type in allowed_types
  }
}
```

Typical policies mirror the ones from the pipelines lesson: allowed instance types and regions,
mandatory tags, no public buckets, no deletions in production without review.

```question
id: tf-hcp-soft-mandatory
prompt: A Sentinel policy with the soft-mandatory enforcement level fails during a run. What happens?
choices:
  - text: The run stops, but a user with the right permission can override the failure and continue
    correct: true
  - text: The run continues with a warning
    why: That is the advisory level.
  - text: The run stops and cannot continue under any circumstances
    why: That is hard-mandatory.
  - text: The policy is skipped for that run
explanation: Soft-mandatory suits rules with legitimate exceptions, such as a one-off larger instance.
```

## Run tasks and cost estimation

**Run tasks** call external services during a run — a security scanner, a cost tool, a ticketing
system. Each is configured for a stage (pre-plan, post-plan, pre-apply or post-apply) and as
advisory or mandatory. **Cost estimation** shows the estimated monthly cost of a plan, so policies
and reviewers can react to an expensive change.

## Private registry and no-code provisioning

The **private registry** is the organisation's own Terraform Registry. Teams publish modules (from
a repository, tagged with versions) and even providers, and reference them as
`app.terraform.io/acme/vpc/aws`, with documentation generated from the code. Modules can also be
tested in the registry with `terraform test`.

A module in the registry can be made **no-code ready**. People who do not write Terraform can then
create a workspace from it in the UI, fill in the variables, and get the infrastructure — an
approved, standard pattern — without touching code.

## Health: drift detection and continuous validation

**Health assessments** run on a schedule in the background:

- **Drift detection** runs a refresh-only plan and reports resources that changed outside
  Terraform.
- **Continuous validation** re-evaluates `check` blocks and other custom conditions, for example
  a certificate about to expire or an endpoint that stopped answering.

Failures show in the workspace and can be sent as notifications to email, Slack or a webhook.

## Seeing the whole estate

With hundreds of workspaces, inventory matters. **Explorer** lists workspaces, modules, providers
and Terraform versions across the organization — which workspaces still use an old provider, which
module versions are in use, which runs are failing. HCP Terraform also offers **Stacks**, a way to
deploy the same set of components repeatedly — across many environments, regions or accounts — and
manage them together, which goes beyond what one workspace per root module can do.

```card
id: c-hcp-enforcement
front: What are Sentinel's enforcement levels?
back: "advisory (warn and continue), soft-mandatory (stop, but authorised users can override), hard-mandatory (stop, no override). OPA policies are advisory or mandatory."
```

```reflect
id: r-hcp-governance
prompt: Design the HCP Terraform setup for a company with a platform team and three product teams. Which projects, permissions and policies would you create?
answer: "One project per product team plus a platform project for shared networking. Each product team gets write access to its project's non-production workspaces and plan access to production; the platform team approves production applies and owns the policy sets. Policies: hard-mandatory for no public buckets and mandatory tags, soft-mandatory for instance type limits (so exceptions can be approved), advisory for cost thresholds. Shared modules live in the private registry, variable sets carry shared settings, dynamic credentials replace keys, and health assessments run on production workspaces."
```
