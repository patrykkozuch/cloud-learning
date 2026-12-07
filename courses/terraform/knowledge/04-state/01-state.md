---
title: Terraform state
minutes: 20
objectives:
  - Explain what the state file records and why Terraform needs it
  - Describe how refresh and drift detection use state
  - Inspect state with the CLI and change addresses safely
key_points:
  - State maps each resource address in your configuration to a real object, and records metadata such as dependencies and the provider used
  - During plan Terraform refreshes state from the real world, then compares it with the configuration
  - "By default state is a local file, `terraform.tfstate`, with the previous version in `terraform.tfstate.backup`"
  - State can contain secrets in plain text — `sensitive = true` only hides values in CLI output
  - "Never edit state by hand: use `terraform state` commands and `moved`, `removed` and `import` blocks"
pretest: [tf-state-purpose, tf-state-sensitive]
---

Terraform does not rediscover your infrastructure from tags or names. It records, in **state**,
which real object belongs to each resource address:

```mermaid
flowchart LR
  cfg["Configuration<br/>aws_s3_bucket.logs"] --- st[(State)]
  st --- real["Real bucket<br/>acme-app-logs"]
```

## What is in the state file

With the default **local backend**, state is a JSON file, `terraform.tfstate`, next to your
configuration. A trimmed example:

```json
{
  "version": 4,
  "terraform_version": "1.12.2",
  "serial": 7,
  "lineage": "3f1b2c0e-…",
  "outputs": { "bucket_arn": { "value": "arn:aws:s3:::acme-app-logs", "type": "string" } },
  "resources": [
    {
      "mode": "managed",
      "type": "aws_s3_bucket",
      "name": "logs",
      "provider": "provider[\"registry.terraform.io/hashicorp/aws\"]",
      "instances": [
        { "attributes": { "id": "acme-app-logs", "arn": "arn:aws:s3:::acme-app-logs", "…": "…" } }
      ]
    }
  ]
}
```

- `resources` maps each address to the object's ID and **all of its attributes**.
- `serial` increases with every write; `lineage` identifies this state's history, so Terraform
  can refuse to overwrite it with an unrelated state.
- The previous version is kept in `terraform.tfstate.backup`.

## Why Terraform needs state

1. **Mapping to the real world.** Most resources cannot be found reliably from configuration
   alone — two buckets could carry the same tags. State says which object is which.
2. **Metadata.** State records dependencies, so Terraform can delete resources in the right
   order even after you have removed them from the configuration, and which provider
   configuration manages each one.
3. **Performance.** Attributes are cached. On large infrastructures you can plan with
   `-refresh=false` and trust the cache rather than call thousands of APIs.
4. **Collaboration.** Shared state is how a team agrees on what exists — more in the next lesson.

## Refresh and drift

During `plan` and `apply`, Terraform **refreshes**: it asks each provider for the current
attributes of every object in state. If someone changed a resource outside Terraform — a tag
edited in the console, a rule added by hand — that is **drift**. The plan notes the change and
proposes to put things back the way the configuration says.

If the outside change was intentional, update the configuration to match, or accept the real
values into state without changing anything: `terraform apply -refresh-only`. The Maintaining
infrastructure module returns to drift in detail.

```question
id: tf-state-drift-plan
prompt: Someone added a tag to a Terraform-managed bucket in the console. The configuration does not have that tag. What does the next `terraform plan` propose?
choices:
  - text: To update the bucket in place, removing the tag so it matches the configuration
    correct: true
  - text: Nothing — Terraform only looks at its state file
    why: Plan refreshes state from the real world first, so it sees the new tag.
  - text: To destroy and recreate the bucket
    why: Tags can be changed in place.
  - text: To add the tag to the configuration files
    why: Terraform never edits your configuration.
explanation: The configuration is the desired state. To keep the tag, add it to the code; to stop managing tags there, use `ignore_changes`.
```

## Secrets live in state

Every attribute is stored, including generated passwords, private keys and connection strings,
in plain text. `sensitive = true` only redacts them in terminal output.

:::warning Treat state as a secret
Never commit state files to Git. Store team state in an encrypted backend, restrict who can read
it, and remember that anyone with read access to state can read every secret in it. The Secrets
module shows how ephemeral values and write-only arguments keep secrets out of state altogether.
:::

## Looking inside, and changing addresses safely

Read state with the CLI rather than opening the JSON:

| Command | Shows |
|---|---|
| `terraform state list` | Every resource address in state (filter with a prefix: `terraform state list module.network`) |
| `terraform state show <address>` | All attributes of one resource |
| `terraform show` | The whole state, or a saved plan, in readable form (`-json` for tools) |
| `terraform output` | Root module outputs |

Renaming `aws_s3_bucket.logs` to `aws_s3_bucket.app_logs` looks to Terraform like *delete one,
create another*. Tell it the object simply moved:

```hcl
moved {
  from = aws_s3_bucket.logs
  to   = aws_s3_bucket.app_logs
}
```

Other state operations: `terraform state mv` does the same as a `moved` block, imperatively;
`terraform state rm` (or a `removed` block) makes Terraform forget an object without destroying
it; `import` blocks adopt existing objects. Prefer the blocks — they go through code review and
show up in the plan.

```question
id: tf-moved
prompt: You renamed a resource in your configuration and do not want Terraform to destroy and recreate it. What should you add?
choices:
  - text: A `moved` block from the old address to the new one
    correct: true
  - text: "`lifecycle { prevent_destroy = true }`"
    why: That makes the plan fail instead of fixing the address.
  - text: A `depends_on` argument
  - text: A `replace_triggered_by` argument
explanation: A `moved` block records the rename in code; Terraform updates the state address during the next plan and apply.
```

```card
front: What does `terraform state rm` do to the real resource?
back: Nothing — Terraform just stops managing it. The object keeps running in the cloud.
```

```reflect
prompt: Why does Terraform need a state file at all, instead of reading everything from the cloud each time?
answer: Most resources cannot be reliably matched to configuration by looking at the cloud alone. State records which real object belongs to each address, tracks metadata such as dependencies, and caches attributes for performance on large infrastructures.
```
