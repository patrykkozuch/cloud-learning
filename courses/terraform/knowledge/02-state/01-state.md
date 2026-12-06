---
title: Terraform state
minutes: 15
objectives:
  - Explain what the state file records and why
  - Describe remote backends and state locking
  - Refactor safely with `moved` blocks and `terraform state` commands
key_points:
  - State maps each resource address in your configuration to a real object, and caches its attributes so Terraform can plan changes
  - State can contain secrets in plain text — `sensitive = true` only hides values in CLI output
  - Teams keep state in a remote backend with locking, so two applies cannot write it at the same time
  - A `moved` block (or `terraform state mv`) renames an address without destroying the real resource
pretest: [tf-state-purpose, tf-state-sensitive]
labs: [variables-outputs, module-challenge]
---

Terraform does not rediscover your infrastructure from tags or names. It records, in **state**,
which real object belongs to each resource address:

```mermaid
flowchart LR
  cfg["Configuration<br/>aws_s3_bucket.logs"] --- st[(State)]
  st --- real["Real bucket<br/>app-logs"]
```

During `plan`, Terraform refreshes the state from the real world, then compares it with your
configuration. That is how it knows whether to create, update, replace or delete.

## Local and remote state

By default state is a local file, `terraform.tfstate`. That breaks down in a team: everyone
needs the latest copy, and two people applying at once would overwrite each other. A **remote
backend** stores state centrally — an S3 bucket, HCP Terraform, Azure Storage, Google Cloud
Storage — and **locks** it during operations that write it.

```hcl
terraform {
  backend "s3" {
    bucket       = "acme-terraform-state"
    key          = "network/terraform.tfstate"
    region       = "eu-west-1"
    use_lockfile = true # S3-native locking; DynamoDB-based locking is deprecated
  }
}
```

:::warning Secrets in state
Passwords and keys that resources return end up in state as plain text. Encrypt the backend,
restrict who can read it, and never commit state files to Git.
:::

## Changing addresses safely

Renaming `aws_s3_bucket.logs` to `aws_s3_bucket.app_logs` looks to Terraform like *delete one,
create another*. Tell it the object simply moved:

```hcl
moved {
  from = aws_s3_bucket.logs
  to   = aws_s3_bucket.app_logs
}
```

Useful commands: `terraform state list`, `terraform state show <address>`, `terraform state mv`,
`terraform state rm` (stop managing without deleting), and `import` blocks to adopt existing resources.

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
