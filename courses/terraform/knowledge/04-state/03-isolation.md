---
title: "Isolating state: workspaces or file layout"
minutes: 20
objectives:
  - Explain why one big state file is risky
  - Use CLI workspaces and know their limits
  - Organise environments and components with a file layout
  - Read another configuration's outputs with `terraform_remote_state`
key_points:
  - Separate state limits the blast radius of a mistake and lets teams work in parallel without waiting for one lock
  - "CLI workspaces keep several states for one configuration (`terraform workspace new/select/list/show/delete`); `terraform.workspace` holds the current name"
  - Workspaces share one backend and set of credentials and are invisible in the code, so they are a poor way to separate production from staging
  - "A file layout — one folder per environment and component, each with its own backend key — gives strong, visible isolation"
  - "`terraform_remote_state` reads the root-module outputs of another state, read-only; the reader needs read access to that whole state"
pretest: [tf-workspace-current, tf-workspace-isolation]
labs: [state-isolation]
---

If all your infrastructure — networks, databases, every service, in every environment — lives in
one configuration with one state file, every `plan` refreshes everything, everyone waits for the
same lock, and a single mistake (a typo, a bad `-target`, a corrupted state) can damage all of it,
production included. The cure is **isolation**: several smaller states.

There are two ways to get there: **workspaces** and **file layout**.

## CLI workspaces

A working directory can hold several named states, called workspaces. Everyone starts in
`default`, which cannot be deleted:

```bash
terraform workspace show            # default
terraform workspace new test        # create and switch to "test"
terraform workspace list            #   default
                                    # * test
terraform workspace select default  # switch back
terraform workspace delete test     # only works if its state is empty (or with -force)
```

Each workspace has its own state, so `terraform apply` in `test` creates a second, independent
copy of everything. The configuration can see which workspace it runs in:

```hcl
resource "aws_s3_bucket" "data" {
  bucket = "app-${terraform.workspace}-data"
}
```

Where do the states go? With the local backend, non-default workspaces live in
`terraform.tfstate.d/<workspace>/terraform.tfstate`. With S3 they are stored under a prefix:
`env:/<workspace>/<key>`.

Workspaces are handy for quick, throwaway copies — testing a change to a module without touching
the main deployment. They are a poor way to separate *environments*:

- All workspaces share the **same backend and credentials**, so you cannot keep production state
  in a separate, locked-down account.
- They are **invisible in the code**: nothing in the repository tells you which workspaces exist,
  and the only reminder of where you are is a command you have to remember to run.
- It is easy to run `apply` in the wrong workspace.
- Differences between environments become conditionals on `terraform.workspace`, which pile up.

:::note Not the same as HCP Terraform workspaces
In HCP Terraform, a *workspace* is a whole unit of configuration, state, variables, permissions
and run history. CLI workspaces are only multiple states for one working directory. The HCP
Terraform module explains the difference.
:::

```question
id: tf-workspace-s3-path
prompt: A configuration uses the S3 backend with `key = "app/terraform.tfstate"`. Where is the state for the CLI workspace `staging` stored?
choices:
  - text: "Under `env:/staging/app/terraform.tfstate` in the same bucket"
    correct: true
  - text: In a separate bucket named after the workspace
  - text: "In `terraform.tfstate.d/staging/` on your laptop"
    why: That is where the local backend keeps workspace states.
  - text: In the same object as the default workspace, in a separate section
explanation: "The S3 backend stores non-default workspaces under `workspace_key_prefix`, which defaults to `env:`."
```

## File layout

The alternative — and the approach recommended for environments — is to give every environment,
and every component within it, its own folder and its own state:

```text
live/
  global/
    s3/                 # the state bucket itself
  stage/
    vpc/
    services/
      frontend-app/
    data-stores/
      mysql/
  prod/
    vpc/
    services/
      frontend-app/
    data-stores/
      mysql/
modules/                # reusable code that the folders above call
```

Each folder is a root module with its own backend `key` (for example
`prod/data-stores/mysql/terraform.tfstate`), and prod can live in a different AWS account with
its own credentials. Looking at the repository tells you exactly what is deployed where.
Components that change at different rates — the VPC rarely, an app many times a day — no longer
share a lock or a blast radius.

The costs are real: code is duplicated between environments (modules, coming next, fix most of
that), you run `apply` in several folders, and resources can no longer reference each other
directly across folders.

## Sharing data between states

The app in `stage/services/frontend-app` needs the VPC ID and the database address from other
folders. The `terraform_remote_state` data source reads another state's **root-module outputs**:

```hcl
data "terraform_remote_state" "db" {
  backend = "s3"

  config = {
    bucket = "acme-terraform-state"
    key    = "stage/data-stores/mysql/terraform.tfstate"
    region = "eu-west-1"
  }
}

locals {
  db_address = data.terraform_remote_state.db.outputs.address
}
```

It is read-only: the app can never change the database's state. Two cautions apply. Only
**outputs** are readable, so the producer must export what consumers need. And the reader needs
permission to read the **entire** state snapshot, secrets included. For that reason many teams
publish shared values elsewhere — SSM Parameter Store, or simply data sources that look up
resources by tag or name — and keep remote state access narrow.

```question
id: tf-remote-state-outputs
prompt: A service reads the database configuration's state with `terraform_remote_state`. Which values can it access?
choices:
  - text: Only the root-module outputs of the database configuration
    correct: true
  - text: Every resource attribute in that state, as `data.terraform_remote_state.db.resources`
    why: Only outputs are exposed through the data source, even though the whole snapshot is read.
  - text: Its input variables
  - text: Nothing until the database team grants each attribute individually
explanation: Outputs are the contract between configurations. Add an output in the producer for every value consumers need.
```

```card
id: c-state-workspace-commands
front: Which commands manage CLI workspaces?
back: "`terraform workspace new | select | list | show | delete` — and `terraform.workspace` in the configuration holds the current name."
```

```reflect
id: r-state-isolation
prompt: Your team keeps dev, staging and prod in CLI workspaces of one configuration. Argue for moving to a file layout, using concrete failure scenarios.
answer: "With workspaces, a developer who forgets to switch can apply to prod, and all environments share one backend and credentials, so dev access implies prod access. Nothing in Git shows what is deployed where, and environment differences turn into terraform.workspace conditionals. A file layout puts each environment in its own folder and state (even its own account), makes the deployment visible in code, and limits the blast radius of mistakes."
```
