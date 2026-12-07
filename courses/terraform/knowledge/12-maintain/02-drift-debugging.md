---
title: Drift, state inspection and debugging
minutes: 20
objectives:
  - Detect drift and choose whether to revert it, accept it or ignore it
  - Use refresh-only plans and applies
  - Inspect state and outputs with the CLI
  - Turn on verbose logging and read the logs
key_points:
  - "Drift is any difference between real infrastructure and the state Terraform last recorded; every plan refreshes and reports it"
  - "Revert drift by applying the configuration, accept it by changing the code (or `terraform apply -refresh-only` for values the code does not set), or ignore it with `ignore_changes`"
  - "`terraform plan -refresh-only` shows only what changed outside Terraform; `terraform refresh` is a deprecated alias for `apply -refresh-only -auto-approve`"
  - "`terraform state list`, `state show`, `show` and `output` inspect state without editing it"
  - "`TF_LOG` turns on verbose logs (TRACE, DEBUG, INFO, WARN, ERROR, or JSON); `TF_LOG_PATH` writes them to a file; `TF_LOG_CORE` and `TF_LOG_PROVIDER` set levels separately"
pretest: [tf-refresh-only, tf-log-levels]
---

Infrastructure changes when nobody is running Terraform. Someone fixes an incident in the
console, an autoscaler adds capacity, an operator deletes a resource. Day-two work is noticing
those changes and deciding what to do about them.

## Detecting drift

Every `terraform plan` starts by **refreshing**: it reads the current attributes of each object in
state. Differences between that and the last recorded state are **drift**, and the plan lists
them before its proposed actions:

```text
Note: Objects have changed outside of Terraform

Terraform detected the following changes made outside of Terraform since the
last "terraform apply" which may have affected this plan:

  # aws_security_group.web has changed
  ~ resource "aws_security_group" "web" {
      ~ ingress = [
          + {
              + from_port   = 22
              + to_port     = 22
              + cidr_blocks = ["0.0.0.0/0"]
                # (4 unchanged attributes hidden)
            },
        ]
    }
```

To see **only** the drift, without the proposed actions, use a refresh-only plan:

```bash
terraform plan -refresh-only
```

Run it on a schedule — a nightly CI job, or HCP Terraform's drift detection — so drift is found
before it surprises someone in the middle of a change.

## What to do about drift

Each change outside Terraform calls for one of three responses:

| Response | When | How |
|---|---|---|
| **Revert** | The change was a mistake, or an emergency fix that should not stay | `terraform apply` — the configuration wins and the change is undone |
| **Accept** | The change was right and should be kept | Update the configuration to match, then plan until there are no changes. For values the code does not set, `terraform apply -refresh-only` records them in state without touching infrastructure |
| **Ignore** | Another system legitimately owns the attribute | `lifecycle { ignore_changes = [...] }` |

A deleted resource is drift too: the refresh finds it gone, removes it from state, and the plan
proposes to create it again.

The older `terraform refresh` command updates state to match reality without showing you what will
change first. It is deprecated: it is the same as `terraform apply -refresh-only -auto-approve`.
Use the refresh-only plan and apply instead, which let you review the changes first.

```question
id: tf-drift-accept
prompt: An engineer raised a queue's message retention period in the console during an incident, and the team wants to keep the new value. What should happen next?
choices:
  - text: Change the retention period in the configuration to the new value and confirm that the plan shows no changes
    correct: true
  - text: Run `terraform apply`
    why: That would set the retention period back to the value in the code.
  - text: Run `terraform apply -refresh-only` and leave the code as it is
    why: The state would match, but the code still says the old value, so the next normal plan reverts it.
  - text: Add `prevent_destroy` to the queue
explanation: When the configuration sets an attribute, the configuration must change to keep a new value.
```

## Inspecting state

When something looks wrong, look at what Terraform knows before you change anything:

| Command | Shows |
|---|---|
| `terraform state list` | Every address in state, optionally filtered: `terraform state list module.app` |
| `terraform state show ADDRESS` | All attributes of one resource |
| `terraform show` | The whole state in readable form; `terraform show tfplan` shows a saved plan; `-json` for tools |
| `terraform output` | Root module outputs; `terraform output -raw NAME` for scripts, `-json` for all |
| `terraform state pull` | The raw state JSON from the backend |

Commands that **change** state — `state mv`, `state rm`, `state push`, `import` — deserve extra
care: take a backup (`terraform state pull > backup.tfstate`) first, and prefer the moved,
removed and import blocks, which go through a plan.

## Verbose logging

When an error makes no sense — a provider fails mysteriously, a plan hangs, authentication goes
wrong — turn on Terraform's logs with the `TF_LOG` environment variable:

```bash
export TF_LOG=DEBUG
export TF_LOG_PATH=./terraform.log    # without it, logs go to stderr
terraform plan
```

- Levels, from most to least verbose: `TRACE`, `DEBUG`, `INFO`, `WARN`, `ERROR`. `TF_LOG=JSON`
  logs at TRACE level in JSON, for tools.
- `TF_LOG_CORE` and `TF_LOG_PROVIDER` set the level for Terraform core and for providers
  separately — useful when a provider's API calls are what you need to see.
- Logs can contain sensitive values and request details. Do not paste them anywhere public
  without reading them first, and unset `TF_LOG` when you are done.

Other debugging helpers: `terraform validate` for configuration errors, `terraform console` to
evaluate expressions against the current state, `terraform graph` to see dependencies, and
`terraform providers` and `terraform version` to check what is installed.

```card
id: c-maint-drift-responses
front: What are the three responses to drift?
back: "Revert it (`terraform apply`), accept it (update the code; `apply -refresh-only` for values the code does not set), or ignore it (`ignore_changes`)."
```

```reflect
id: r-maint-drift-process
prompt: Design a lightweight process for drift in your team's production environment.
answer: "A scheduled job runs `terraform plan -refresh-only` (or HCP Terraform drift detection) every night and notifies the team when it finds changes. Each drift item gets an owner who decides to revert it, accept it in code, or ignore the attribute. Emergency console changes are allowed, but must be followed by a pull request that updates the code within a day. Over time, drift reports show which manual habits to automate."
```
