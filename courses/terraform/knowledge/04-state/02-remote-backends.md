---
title: Remote backends and locking
minutes: 25
objectives:
  - Explain why local state and state in Git break down for teams
  - Configure the S3 backend with encryption and S3-native locking
  - Bootstrap a state bucket and migrate existing state into it
  - Use partial backend configuration and recover from a stuck lock
key_points:
  - "A remote backend gives a team one shared copy of state, locking, encryption at rest and, with bucket versioning, a history to recover from"
  - "S3 backend essentials: `bucket`, `key`, `region`, `encrypt = true` and `use_lockfile = true`; DynamoDB locking is deprecated since Terraform 1.11"
  - "Bootstrap: create the state bucket with local state, add the `backend` block, then run `terraform init` to copy the state across"
  - The backend block cannot use variables, locals or references; share settings with `terraform init -backend-config=FILE`
  - "Locks are taken automatically; release a stuck lock with `terraform force-unlock LOCK_ID` only when you are sure nothing is running"
pretest: [tf-locking, tf-backend-variables]
labs: [remote-state]
---

A local `terraform.tfstate` works for one person on one laptop. On a team it fails in three ways:

- **Shared storage.** Everyone needs the latest state. Copies on laptops diverge, and applying
  with a stale copy recreates or deletes things.
- **Locking.** Two people applying at the same moment race each other and can corrupt state.
- **Secrets.** State holds secrets in plain text, so it must be stored securely.

Putting state in Git solves none of them: someone will forget to pull before applying or push
afterwards, Git has no locks, and the secrets would sit in every clone of the repository.

## Remote backends

A **backend** decides where state is stored. Remote backends keep it in a shared, durable place
and lock it during any operation that could write it:

| Backend | Stores state in | Locking |
|---|---|---|
| `s3` | Amazon S3 | Lock file in the bucket (`use_lockfile`) |
| `azurerm` | Azure Blob Storage | Blob leases |
| `gcs` | Google Cloud Storage | Built in |
| `pg`, `consul`, `kubernetes`, `http`, ... | A database, Consul, a Kubernetes secret, a REST API | Varies |
| HCP Terraform (`cloud` block) | HashiCorp's service | Built in, plus run history |

## The S3 backend

```hcl
terraform {
  backend "s3" {
    bucket       = "acme-terraform-state"
    key          = "global/s3/terraform.tfstate" # path of this configuration's state
    region       = "eu-west-1"
    encrypt      = true                          # server-side encryption of the state object
    use_lockfile = true                          # S3-native locking
  }
}
```

With `use_lockfile = true`, Terraform creates `terraform.tfstate.tflock` next to the state using
an S3 conditional write that only succeeds if no lock exists. Older setups used a DynamoDB table
(`dynamodb_table`) for locking; that option is **deprecated since Terraform 1.11**, when
S3-native locking became generally available.

The bucket itself deserves care:

- **Versioning** keeps every previous state version, so you can recover from a bad apply or a
  corrupted write.
- **Encryption** by default, with SSE-S3 or a KMS key, and **block all public access**.
- **Least-privilege access**: only people and pipelines that run Terraform should read it.
- `lifecycle { prevent_destroy = true }` on the bucket resource stops an accidental
  `terraform destroy` from deleting all your state.

## Bootstrapping: the chicken and the egg

The state bucket must exist before any configuration can store state in it. The usual answer:

1. Write a configuration that creates the bucket (versioned, encrypted, private) and apply it
   with **local** state.
2. Add the `backend "s3"` block pointing at that bucket.
3. Run `terraform init`. Terraform notices the new backend and asks whether to copy the existing
   state into it. Answer `yes` (or pass `-migrate-state`, plus `-force-copy` to skip the
   question).

From then on, the bucket's own configuration keeps its state in the bucket. To go back to local
state — for example before deleting the bucket — remove the backend block and run
`terraform init -migrate-state` again.

```question
id: tf-backend-migrate
prompt: A configuration has local state. You add a `backend "s3"` block and run `terraform init`. What happens?
choices:
  - text: Terraform detects the backend change and offers to copy the existing local state into S3
    correct: true
  - text: Terraform starts with empty remote state and plans to recreate everything
    why: Init offers to migrate; it never silently discards existing state.
  - text: Init fails until you delete `terraform.tfstate`
  - text: Nothing changes until you run `terraform state push`
    why: "`state push` is a low-level tool for repairs; init handles migrations."
explanation: "Backend changes require `terraform init`, which migrates state when you agree (`-migrate-state`, `-force-copy` for automation)."
```

## The backend block's limits

The backend is configured before Terraform evaluates anything else, so the `backend` block
**cannot use variables, locals or references**: `bucket = var.state_bucket` is an error. That
leads to copy-pasted settings across many configurations. **Partial configuration** reduces it —
leave the shared settings out of the block and pass them at init time:

```hcl
# backend.hcl — shared by every configuration
bucket       = "acme-terraform-state"
region       = "eu-west-1"
encrypt      = true
use_lockfile = true
```

```hcl
# main.tf — only what is unique to this configuration
terraform {
  backend "s3" {
    key = "stage/data-stores/mysql/terraform.tfstate"
  }
}
```

```bash
terraform init -backend-config=backend.hcl
```

The `key` must still be unique per configuration — two configurations sharing a key would
overwrite each other's state. Tools such as Terragrunt generate backend blocks to remove the
remaining repetition.

```card
id: c-state-partial-config
front: What is partial backend configuration?
back: Leaving some backend settings out of the `backend` block and supplying them at init time with `-backend-config=FILE` or `-backend-config="key=value"` — the workaround for "no variables in backend blocks".
```

## Locks in practice

Every command that may write state — `plan`, `apply`, `destroy`, `import`, `state mv` — takes the
lock first and releases it at the end. If someone else holds it, you see who and since when:

```text
Error: Error acquiring the state lock
Lock Info:
  ID:        6b4c1c0e-…
  Operation: OperationTypeApply
  Who:       alice@laptop
  Created:   2026-03-02 09:14:55 UTC
```

- `-lock-timeout=5m` waits for the lock instead of failing at once — useful in CI.
- If a process crashed and left a lock behind, `terraform force-unlock <LOCK_ID>` removes it.
  Use it only when you are certain nothing is running; unlocking under a live apply invites the
  corruption that locks exist to prevent.
- `-lock=false` disables locking. Do not use it on shared state.

```question
id: tf-force-unlock-when
prompt: A CI job was killed during `terraform apply`, and now every plan fails with "Error acquiring the state lock". What should you do?
choices:
  - text: Confirm that no Terraform process is still running against this state, then run `terraform force-unlock` with the lock ID from the error
    correct: true
  - text: Run all future commands with `-lock=false`
    why: That removes the protection permanently and invites concurrent writes.
  - text: Delete the state file and start again
    why: You would lose the mapping to every real resource.
  - text: Wait — locks expire automatically after an hour
    why: Backend locks do not expire on their own; a stale lock stays until removed.
explanation: force-unlock removes a lock that its owner can no longer release. The lock ID is printed in the error message.
```

```reflect
id: r-state-bucket-protection
prompt: List the settings you would put on an S3 bucket that holds Terraform state, and the risk each one addresses.
answer: Versioning (recover from a bad write or accidental deletion), default encryption (state contains secrets), block public access and least-privilege IAM (only Terraform users and pipelines can read the secrets), prevent_destroy on the bucket resource (a destroy cannot wipe all state), and S3-native locking (concurrent applies cannot corrupt state).
```
