---
title: HCP Terraform basics
minutes: 25
objectives:
  - Describe what HCP Terraform provides for teams
  - Organise infrastructure into organizations, projects and workspaces
  - Connect a configuration with the cloud block and run it from the CLI
  - Choose between VCS-driven, CLI-driven and API-driven workflows and between execution modes
  - Manage workspace variables and variable sets
key_points:
  - "HCP Terraform (formerly Terraform Cloud) runs Terraform for teams: remote runs, state storage with locking and history, variables, access control and an audit trail; Terraform Enterprise is the self-hosted edition"
  - "Organizations contain projects, which group workspaces; a workspace holds one configuration's state, variables, settings, permissions and run history"
  - "An HCP workspace is far more than a CLI workspace, which is only an extra state for one working directory"
  - "The `cloud` block connects a configuration to an organization and workspace; `terraform login` stores an API token"
  - "Runs are VCS-driven (commits and pull requests), CLI-driven (`terraform plan` and `apply` streamed from a remote run) or API-driven"
  - "Execution modes: remote (on HCP-managed workers), agent (on your own agents) or local (HCP stores only the state)"
  - "Variables can be Terraform or environment variables, marked sensitive; variable sets share them across workspaces and projects"
pretest: [tf-hcp-runs, tf-hcp-workspace-vs-cli]
---

The previous modules built up a list of things a team needs around the Terraform CLI: remote
state with locking, a pipeline that plans on pull requests, secure credentials, policies, an audit
trail. **HCP Terraform** — called Terraform Cloud until 2024 — is HashiCorp's service that provides
them in one place. **Terraform Enterprise** is the self-hosted edition of the same product, for
organisations that must run everything in their own environment.

## Organizations, projects and workspaces

```mermaid
flowchart TB
  org[Organization: acme] --> p1[Project: networking]
  org --> p2[Project: orders]
  p1 --> w1[Workspace: network-prod]
  p1 --> w2[Workspace: network-stage]
  p2 --> w3[Workspace: orders-prod]
  p2 --> w4[Workspace: orders-stage]
```

- An **organization** is the top level: billing, single sign-on, teams, policies.
- **Projects** group related workspaces, and permissions and variable sets can be granted per
  project — for example, the orders team gets write access to the orders project only.
- A **workspace** is the unit of work: one configuration (usually one root module and
  environment), with its own **state**, **variables**, **settings** (Terraform version, working
  directory, execution mode), **permissions** and **run history**.

:::warning Two kinds of "workspace"
An HCP Terraform workspace is a complete, separately permissioned environment. A **CLI workspace**
(`terraform workspace new`) is only an additional state file for the same working directory, with
the same backend and credentials. They share a name and little else.
:::

## Connecting a configuration: the cloud block

To use HCP Terraform from the CLI, add a `cloud` block and log in:

```hcl
terraform {
  cloud {
    organization = "acme"

    workspaces {
      project = "orders"
      name    = "orders-prod"
    }
  }
}
```

```bash
terraform login      # opens the browser, creates an API token, saves it in credentials.tfrc.json
terraform init       # connects to the workspace; offers to migrate existing state into it
```

Instead of `name`, `workspaces { tags = [...] }` selects a group of workspaces carrying those tags,
and you pick one with `terraform workspace select`. The `cloud` block replaces a `backend` block —
a configuration has one or the other. Environment variables such as `TF_CLOUD_ORGANIZATION` and
`TF_WORKSPACE` can supply the same settings.

## Run workflows

| Workflow | How runs start | Typical use |
|---|---|---|
| **VCS-driven** | The workspace is connected to a repository and branch. A pull request gets a **speculative plan** (it can never be applied) posted to the PR; a merge starts a real run | The standard team workflow |
| **CLI-driven** | `terraform plan` and `terraform apply` on your machine start a run in HCP Terraform and stream its output to your terminal | Developers working from the command line, existing pipelines |
| **API-driven** | A tool uploads a configuration version and starts a run through the API | Custom automation and integrations |

Each run follows the same stages: plan, optional cost estimation, policy checks and run tasks,
then apply — automatically if the workspace has **auto-apply** enabled, otherwise after someone
with permission approves it in the UI. Every run is recorded with who started it, the plan and
the logs.

**Run triggers** connect workspaces: when `network-prod` finishes applying, it can queue a run in
`orders-prod`, which reads the network's outputs.

```question
id: tf-hcp-speculative
prompt: A workspace is connected to a GitHub repository. A developer opens a pull request. What does HCP Terraform do?
choices:
  - text: It runs a speculative plan and reports the result on the pull request; the plan cannot be applied
    correct: true
  - text: It applies the pull request's changes so reviewers can test them
    why: Applies happen only for the workspace's tracked branch, after merge.
  - text: Nothing until the pull request is merged
  - text: It locks the workspace until the pull request is closed
explanation: Speculative plans show reviewers what the change would do, without any risk.
```

## Execution modes

- **Remote** (the default): plans and applies run on workers managed by HCP Terraform.
- **Agent**: runs execute on **HCP Terraform agents** you install inside your own network — for
  infrastructure that is not reachable from the internet, such as an on-premises vSphere.
- **Local**: Terraform runs on your machine as usual, and HCP Terraform only stores and locks the
  state.

## State in HCP Terraform

Each workspace stores its state: encrypted, locked during runs, and **versioned**, so every past
state can be viewed and downloaded. Other workspaces can read a workspace's outputs — with the
`tfe_outputs` data source from the `tfe` provider, or with `terraform_remote_state` — if the
workspace's settings allow it. Sharing can be limited to specific workspaces, which addresses the
"readers see the whole state" problem from the State module.

## Variables and variable sets

Workspaces hold two kinds of variables:

- **Terraform variables** set input variables, like a tfvars file. They can contain HCL values,
  such as lists and maps.
- **Environment variables** are set in the run's environment — `TF_LOG`, or provider settings
  such as `AWS_REGION`.

Either kind can be marked **sensitive**: it can then be written and used, but never read back in
the UI or API. **Variable sets** define variables once and apply them to many workspaces, a whole
project or the whole organization — shared tags, a region, provider settings. For cloud
credentials, prefer **dynamic provider credentials**: HCP Terraform signs a short-lived identity
token for each run, and AWS, Azure, Google Cloud or Vault exchange it for temporary credentials, so
no long-lived key is stored at all.

```card
id: c-hcp-hierarchy
front: How is HCP Terraform organised?
back: Organization → projects → workspaces. A workspace has its own configuration source, state, variables, settings, permissions and run history.
```

```reflect
id: r-hcp-workflow
prompt: Your team runs Terraform from laptops with an S3 backend. What would change for developers and reviewers if you moved to VCS-driven HCP Terraform workspaces?
answer: "Developers would push branches and open pull requests instead of applying from laptops; every pull request gets a speculative plan posted automatically, and merges trigger the real run, applied automatically or after approval in the UI. State moves into the workspace with locking and version history; variables and credentials live in the workspace or variable sets (ideally with dynamic credentials) instead of on laptops; and every run is recorded with who triggered it. Local plans remain possible with the CLI-driven workflow."
```
