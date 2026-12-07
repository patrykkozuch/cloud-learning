---
title: Refactoring and other gotchas
minutes: 20
objectives:
  - Rename resources, move them into modules and switch loops without replacing infrastructure
  - Stop managing a resource without destroying it
  - Explain why an apply can fail after a clean plan, and what to do
key_points:
  - "To Terraform, a new address is a new resource: renaming a block or moving it into a module plans a destroy and a create"
  - "A `moved` block maps an old address to a new one, so the existing object keeps its identity; it works for renames, moves into modules and count to for_each"
  - "`terraform state mv` does the same imperatively, outside code review"
  - "A `removed` block with `lifecycle { destroy = false }` drops a resource from state without destroying it"
  - "A plan cannot catch everything: name conflicts, quotas, permissions and eventual consistency can still fail an apply"
  - When an apply fails part-way, the state keeps what succeeded; fix the cause and apply again
pretest: [tf-rename-effect, tf-plan-not-guarantee]
labs: [refactor-moved]
---

Code needs refactoring as it grows: better names, a reusable module pulled out, a list turned into
a map. In a programming language, renaming a variable is harmless. In Terraform, the name is part
of the **address** that links code to real objects through state — so a careless rename can
delete production.

## Renames look like replacements

Rename `aws_security_group.instance` to `aws_security_group.web` and plan:

```text
  # aws_security_group.instance will be destroyed
  # (because aws_security_group.instance is not in configuration)
  - resource "aws_security_group" "instance" { … }

  # aws_security_group.web will be created
  + resource "aws_security_group" "web" { … }
```

Terraform sees one address disappear and a new one appear. It has no idea you meant "the same
thing, different name". The same happens when you move a resource into a module (the address gains
a `module.` prefix) or switch from count to for_each (`[0]` becomes `["neo"]`).

## moved blocks

A `moved` block records the rename in code:

```hcl
moved {
  from = aws_security_group.instance
  to   = aws_security_group.web
}
```

Now the plan shows the object being moved, with no destroy and no create:

```text
  # aws_security_group.instance has moved to aws_security_group.web
    resource "aws_security_group" "web" {
        id   = "sg-0a1b…"
        name = "web-instance"
        # (8 unchanged attributes hidden)
    }
```

The same pattern covers the other refactorings:

```hcl
# Into a module
moved {
  from = aws_security_group.web
  to   = module.cluster.aws_security_group.instance
}

# From count to for_each
moved {
  from = aws_iam_user.example[0]
  to   = aws_iam_user.example["neo"]
}

# A whole module renamed
moved {
  from = module.webserver_cluster
  to   = module.web
}
```

Since Terraform 1.8, a moved block can also change the **resource type** when the provider
supports it — for example from `null_resource` to the built-in `terraform_data`.

Keep moved blocks after you have applied them. Other environments, or other teams using your
module, may not have run the refactored code yet; their next plan needs the block to move their
objects too. In a shared module, removing an old moved block is a breaking change.

The imperative alternative is `terraform state mv OLD NEW`. It changes the state immediately,
without a plan and outside code review, and every environment needs its own run. Prefer moved
blocks.

```question
id: tf-moved-into-module
prompt: You move `aws_sqs_queue.orders` from the root module into a new module called `queue`, where it is named `aws_sqs_queue.this`. What prevents Terraform from replacing the queue?
choices:
  - text: "`moved { from = aws_sqs_queue.orders  to = module.queue.aws_sqs_queue.this }`"
    correct: true
  - text: "`moved { from = aws_sqs_queue.orders  to = aws_sqs_queue.this }`"
    why: Resources inside a module are addressed with the module prefix.
  - text: "`lifecycle { prevent_destroy = true }` on the queue"
    why: That would make the plan fail, not fix the address.
  - text: Nothing is needed, because the queue's name stays the same
    why: Terraform matches objects by address, not by name.
explanation: "Moved blocks take full addresses, including `module.` prefixes, instance keys and indexes."
```

## removed blocks

Deleting a resource block destroys the object. To **stop managing** it while leaving it running —
because another team takes it over, or it moves to another configuration — use a `removed` block
instead of the resource block:

```hcl
removed {
  from = aws_s3_bucket.legacy_reports

  lifecycle {
    destroy = false
  }
}
```

The plan shows that Terraform will forget the object, and after the apply it is no longer in
state. (The older way is `terraform state rm`, again imperative and outside review.) Without
`destroy = false`, a removed block simply documents a deliberate destroy.

## Plans that pass and applies that fail

A clean plan means the configuration is valid and Terraform knows what it wants to do. It does
**not** guarantee the cloud will agree. Common surprises:

- **The name is taken.** Someone created an IAM role called `deployer` by hand. Terraform plans to
  create its own `deployer`, and AWS rejects the duplicate at apply time. Terraform only knows
  about objects in its state. Import the existing object (see the Maintaining infrastructure
  module) or choose another name.
- **Limits and permissions.** Quotas, service control policies and missing IAM permissions are
  enforced by the API during apply, not during plan.
- **Eventual consistency.** Many cloud APIs are eventually consistent: a role you just created may
  not be usable for a few seconds. Providers retry most such errors, but now and then an apply fails
  with something like "role cannot be assumed" and simply succeeds when you run it again.
- **Unknown values.** Values that are `(known after apply)` cannot be checked during plan, so a
  computed value that breaks a rule only fails at apply.

When an apply fails part-way, nothing is rolled back: the resources that were created are recorded
in state, and the rest are not. Read the error, fix the cause, run `plan` and `apply` again —
Terraform continues from where it stopped.

:::tip Habits that prevent surprises
Read every plan in full, especially lines with `# forces replacement` and `must be replaced`.
Apply in staging first. Keep changes small, so that a failure is easy to understand. And never
change Terraform-managed resources by hand — every manual change is a future surprise.
:::

```question
id: tf-apply-name-taken
prompt: A plan shows `+ aws_iam_role.deployer` will be created, but the apply fails with "EntityAlreadyExists". What is the most likely cause?
choices:
  - text: A role with that name already exists outside Terraform's state, created by hand or by another configuration
    correct: true
  - text: The plan file was corrupted
  - text: The provider version is too old
  - text: Terraform tried to create the role twice
explanation: Terraform plans against its state. Import the existing role, or rename the new one.
```

```card
id: c-life-moved
front: What can a `moved` block express?
back: "A rename (`aws_x.a` → `aws_x.b`), a move into or out of a module (`module.m.aws_x.a`), a change of instance key (`[0]` → `[\"neo\"]`), a module rename, and — since 1.8, where the provider supports it — a change of resource type."
```

```reflect
id: r-life-refactor
prompt: You want to extract three resources from a large root module into a new child module, in a configuration deployed to staging and production. Describe how you would do it without replacing anything.
answer: "Move the resource blocks into the module and call it from the root. Add a moved block for each resource, from its old root address to its new module.<name>.<type>.<name> address. Run a plan in staging and check it shows only moves — no create or destroy — then apply; repeat in production. Keep the moved blocks in the code so every environment, and anyone else using the configuration, gets the same moves."
```
