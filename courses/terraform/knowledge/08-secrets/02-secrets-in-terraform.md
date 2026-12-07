---
title: Secrets in resources, state and plans
minutes: 25
objectives:
  - Pass a secret to a resource from an environment variable, an encrypted file or a secret store
  - Explain which of these approaches leave the secret in state and plan files
  - Use ephemeral variables and ephemeral resources, and know where ephemeral values are allowed
  - Set secrets with write-only arguments and rotate them by bumping the version
key_points:
  - "Sensitive variables from `TF_VAR_` environment variables, encrypted files (`aws_kms_secrets`, sops) and secret store data sources keep secrets out of code — but the values still land in state and plan files"
  - "Ephemeral values — `ephemeral = true` variables, `ephemeral` resources, ephemeral outputs of child modules — are never stored in state or plan files"
  - "Ephemeral values can only be used in other ephemeral contexts: write-only arguments, provider and provisioner configuration, ephemeral locals, variables and outputs"
  - "Write-only arguments (`password_wo`, `secret_string_wo`, `value_wo`) send a value to the API without storing it; change the matching `_wo_version` to send a new one"
  - "Even with all of this, protect state and plan files: encrypt them and restrict who can read them"
pretest: [tf-data-source-secret-state, tf-ephemeral-where]
labs: [ephemeral-secrets]
---

A database needs a master password. Terraform creates the database, so somehow the password has to
reach Terraform — without being written into the code. There are several ways, with an important
difference in where the secret ends up.

## Three classic approaches

**1. A sensitive variable, set from the environment.**

```hcl
variable "db_password" {
  description = "Master password for the database"
  type        = string
  sensitive   = true
}
```

```bash
export TF_VAR_db_password="$(pass show prod/db)"   # read it from a password manager
terraform apply
```

The code holds no secret. The value comes from wherever the person or pipeline keeps it.

**2. An encrypted file in the repository.** Encrypt the secrets with a KMS key, commit the
ciphertext, and decrypt it during the run — with the `aws_kms_secrets` data source, or with a tool
such as sops. Secrets now live in version control, encrypted, alongside the code.

**3. A secret store, read with a data source.**

```hcl
data "aws_secretsmanager_secret_version" "db" {
  secret_id = "prod/db/master-password"
}

resource "aws_db_instance" "main" {
  # ...
  password = data.aws_secretsmanager_secret_version.db.secret_string
}
```

The secret is managed in Secrets Manager, with access control, audit logs and rotation.

### The catch: state and plan files

All three keep secrets out of the code, but none keeps them out of **state**. The database's
`password` argument is stored in state in plain text, and so is the data source's `secret_string`.
Saved plan files contain them too. `sensitive = true` only hides values in the terminal.

So far, the answer was: protect the state — encrypted backend, strict access, versioning — and treat
plan files as secrets. Newer Terraform versions offer something better.

```question
id: tf-sensitive-var-state
prompt: "A database password comes from `TF_VAR_db_password` into a variable with `sensitive = true`, and is passed to `aws_db_instance.password`. Where can the password still be found?"
choices:
  - text: In the state file and in saved plan files, in plain text
    correct: true
  - text: Nowhere — sensitive values are never written to disk
    why: sensitive only redacts values in CLI output.
  - text: Only in the terminal output of the apply
    why: The terminal output is exactly where sensitive values are hidden.
  - text: Only in the Git history
explanation: Regular arguments are stored in state. Use a write-only argument to keep the password out of state.
```

## Ephemeral values

**Ephemeral** values exist only while Terraform runs. They are never written to state or plan
files. Terraform 1.10 introduced them, and they come in three forms.

**Ephemeral input variables:**

```hcl
variable "api_token" {
  type      = string
  sensitive = true
  ephemeral = true
}
```

Set it like any variable — `TF_VAR_api_token`, `-var`. Because it is not saved in plan files, you
must provide it again when you apply a saved plan.

**Ephemeral resources** fetch or generate a value during each run and then close it again:

```hcl
ephemeral "aws_secretsmanager_secret_version" "db" {
  secret_id = "prod/db/master-password"
}

ephemeral "random_password" "db" {
  length = 24
}
```

They are referenced as `ephemeral.<type>.<name>.<attribute>`. Providers offer ephemeral versions of
things worth keeping out of state: secret store reads, generated passwords, short-lived tokens such
as an EKS cluster's authentication token.

**Ephemeral outputs** pass ephemeral values out of a child module (`ephemeral = true` on the
output). Root modules cannot have them, because root outputs are stored in state.

### Where ephemeral values may go

An ephemeral value can only flow into places that are not persisted:

- **write-only arguments** of resources (next section)
- **provider configuration** — for example a token for the Vault or Kubernetes provider
- provisioner and connection blocks
- other ephemeral values: ephemeral locals, variables, outputs and resources

Using one in an ordinary argument is an error:

```text
Error: Invalid use of ephemeral value

  with aws_ssm_parameter.token,
  on main.tf line 42, in resource "aws_ssm_parameter" "token":
  42:   value = ephemeral.random_password.db.result
```

## Write-only arguments

Since Terraform 1.11, providers can mark arguments as **write-only**: Terraform sends the value to
the API and never stores it. In the AWS provider they end in `_wo`, and each comes with a version
argument:

| Resource | Write-only argument | Version |
|---|---|---|
| `aws_db_instance` | `password_wo` | `password_wo_version` |
| `aws_rds_cluster` | `master_password_wo` | `master_password_wo_version` |
| `aws_secretsmanager_secret_version` | `secret_string_wo` | `secret_string_wo_version` |
| `aws_ssm_parameter` | `value_wo` | `value_wo_version` |

Write-only arguments accept ephemeral values as well as ordinary ones. Putting everything together —
generate a password, store it in Secrets Manager, and give it to the database, all without the
password ever touching state:

```hcl
ephemeral "random_password" "db" {
  length           = 24
  override_special = "!#$%^&*()-_=+"
}

resource "aws_secretsmanager_secret" "db" {
  name = "prod/db/master-password"
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id                = aws_secretsmanager_secret.db.id
  secret_string_wo         = ephemeral.random_password.db.result
  secret_string_wo_version = 1
}

ephemeral "aws_secretsmanager_secret_version" "db" {
  secret_id  = aws_secretsmanager_secret.db.id
  depends_on = [aws_secretsmanager_secret_version.db]
}

resource "aws_db_instance" "main" {
  identifier          = "prod-db"
  engine              = "postgres"
  instance_class      = "db.t4g.micro"
  allocated_storage   = 20
  username            = "app"
  password_wo         = ephemeral.aws_secretsmanager_secret_version.db.secret_string
  password_wo_version = 1
  skip_final_snapshot = true
}
```

The plan shows `secret_string_wo = (write-only attribute)`, and the state stores `null` for it. The
ephemeral `random_password` produces a new value on every run, but that does not matter: Terraform
cannot compare a value it never stored, so it sends a write-only value only when the resource is
created or when the **version changes**. To rotate the password, bump `secret_string_wo_version`
and `password_wo_version` to `2`. Applications read the current password from Secrets Manager.

:::tip Let AWS keep the secret
For RDS there is an even simpler option: `manage_master_user_password = true` makes RDS generate the
master password and keep it in Secrets Manager itself, with rotation. Terraform never sees it.
:::

### Still protect the state

Ephemeral values and write-only arguments shrink the problem, but state still holds plenty that is
sensitive — connection strings, generated keys from older resources, outputs. Keep encrypting the
backend and restricting access.

```question
id: tf-wo-rotate
prompt: "A secret is set with `secret_string_wo = ephemeral.random_password.db.result` and `secret_string_wo_version = 1`. How do you rotate it to a new random value?"
choices:
  - text: Change `secret_string_wo_version` to 2 and apply
    correct: true
  - text: Nothing is needed — the ephemeral password changes on every run, so each apply rotates it
    why: Terraform cannot detect changes to values it never stores, so it only sends write-only values on create or when the version changes.
  - text: Run `terraform apply -replace` on the random password
    why: Ephemeral resources are not in state, so there is nothing to replace.
  - text: Delete the secret from state with `terraform state rm`
explanation: The version argument is the signal that a new write-only value should be sent.
```

```card
id: c-sec-ephemeral-forms
front: What forms do ephemeral values take?
back: "Ephemeral input variables (`ephemeral = true`), ephemeral resources (`ephemeral \"type\" \"name\"`, referenced as `ephemeral.type.name.attr`), ephemeral outputs in child modules, and ephemeral locals that use them."
```

```reflect
id: r-sec-compare
prompt: Compare a secret store data source with an ephemeral resource for reading a database password. What changes in state, and which would you use today?
answer: "Both read the password from the store at run time and keep it out of code. The data source's result is saved in state (and in plan files) in plain text, so anyone who can read state can read the password. The ephemeral resource is read during the run and never saved. Used with a write-only argument such as password_wo, the password never reaches state at all. Today, with a provider that supports it, the ephemeral resource plus a write-only argument is the better choice."
```
