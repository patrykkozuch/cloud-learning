---
title: Secret management basics
minutes: 20
objectives:
  - Explain why secrets must never be stored in plain text in code
  - Compare secret stores such as Vault, AWS Secrets Manager and SSM Parameter Store
  - Authenticate the AWS provider without putting credentials in code
  - Prefer short-lived credentials for people and pipelines
key_points:
  - Secrets committed to Git spread to every clone, backup, CI log and fork, and stay in history even after you delete them
  - "Centralised secret stores — HashiCorp Vault, AWS Secrets Manager, SSM Parameter Store, Google Secret Manager, Azure Key Vault — encrypt secrets and control and audit access"
  - Never put credentials in a provider block; providers read them from environment variables, shared config files and profiles, or the machine's role
  - "People should use short-lived credentials (`aws sso login`, profiles, aws-vault); pipelines should assume IAM roles, ideally through OIDC, instead of storing keys"
pretest: [tf-secret-in-code, tf-provider-credentials]
---

Terraform needs secrets in two places: **credentials** for the providers, so it can call cloud
APIs, and **values for resources** — a database password, an API key, a TLS private key. This
lesson covers the basics and the first kind; the next one covers secrets inside resources and
state.

## Rule one: no secrets in code

This works, and it is a mistake:

```hcl
provider "aws" {
  region     = "eu-west-1"
  access_key = "AKIA…"           # don't
  secret_key = "wJalrXUtnFEMI…"  # don't
}
```

Once committed, the secret is copied to every clone of the repository, every backup, every CI
runner that checks it out, and every fork. Deleting it in a later commit does not help — it stays
in Git history. Anyone who can read the code can now act as you in your AWS account, and bots
scan public repositories for keys like these within minutes.

## Secret management basics

Kinds of secrets:

- **Personal secrets** — your own passwords and SSH keys.
- **Customer secrets** — your users' passwords and personal data. Passwords should be stored as
  slow, salted hashes, never in a form that can be reversed.
- **Infrastructure secrets** — database passwords, API keys, certificates. This is where Terraform
  comes in.

Infrastructure secrets belong in a **secret store** that encrypts them, controls who may read each
one, logs every access, and helps with rotation:

| Store | Notes |
|---|---|
| HashiCorp Vault | Self-hosted or HCP Vault; many secret engines, including dynamic, short-lived database and cloud credentials |
| AWS Secrets Manager | Managed; built-in rotation, for example for RDS passwords |
| AWS Systems Manager Parameter Store | `SecureString` parameters encrypted with KMS; simpler and cheaper, no built-in rotation |
| Google Secret Manager, Azure Key Vault | The equivalents on other clouds |
| 1Password, Bitwarden and similar | Personal and team password managers; fine for people, less so for machines |

They all offer an API and CLI, so both people and tools — including Terraform — can read secrets
without anyone copying them around.

```question
id: tf-secret-deleted-commit
prompt: A colleague committed an AWS access key, noticed, and pushed a second commit that deletes it. What should happen next?
choices:
  - text: Deactivate and rotate the key immediately, because it is still in the Git history and may already have been copied
    correct: true
  - text: Nothing more — the key is gone from the repository
    why: Every earlier commit still contains it, and so does every clone made in the meantime.
  - text: Make the repository private
  - text: Rewrite Git history, and then the key is safe again
    why: Rewriting history helps clean up, but clones and scanners may already have the key. Rotate it first.
explanation: Treat any secret that reached Git as compromised.
```

## Credentials for providers

The AWS provider — like most providers — can find credentials **without them being in the
configuration**. In order of precedence, it reads arguments in the provider block (avoid them for
secrets), then environment variables, then the shared credentials and config files, then the role
of the machine it runs on. So the provider block can stay clean:

```hcl
provider "aws" {
  region = "eu-west-1"
}
```

### People

The simplest option is environment variables:

```bash
export AWS_ACCESS_KEY_ID=AKIA…
export AWS_SECRET_ACCESS_KEY=…
terraform plan
```

Better is to avoid long-lived keys altogether. With IAM Identity Center, `aws sso login --profile
dev` gives you credentials that expire after a few hours, and `AWS_PROFILE=dev terraform plan`
uses them. Tools such as `aws-vault` keep keys in the operating system's keychain and hand out
temporary credentials to each command.

### Machines

For pipelines and servers, the rule is: **no stored keys**. Give the machine an identity instead:

- A server or container in AWS gets an **IAM role** (an EC2 instance profile, an ECS task role),
  and the provider picks up temporary credentials automatically.
- A CI system outside AWS — GitHub Actions, GitLab CI — uses **OIDC federation**: the CI provider
  issues a signed token for each job, and AWS exchanges it for temporary credentials of a role
  that trusts that repository. No secret is stored anywhere.
- HCP Terraform offers the same idea as **dynamic provider credentials**.

The provider can also switch roles itself — useful when one identity deploys to several accounts:

```hcl
provider "aws" {
  region = "eu-west-1"

  assume_role {
    role_arn = "arn:aws:iam::111111111111:role/terraform-deployer"
  }
}
```

A role ARN is not a secret: it only names the role, and AWS still checks whether the caller may
assume it.

```question
id: tf-ci-credentials
prompt: A GitHub Actions workflow runs `terraform apply` against AWS. Which way of providing credentials is the most secure?
choices:
  - text: OIDC federation, so each job gets short-lived credentials for an IAM role that trusts this repository
    correct: true
  - text: An IAM user's access key stored as a repository secret
    why: That works, but the key is long-lived and has to be rotated by hand. If it leaks, it stays valid.
  - text: The access key in the provider block of a private repository
  - text: The access key in `terraform.tfvars`
explanation: Short-lived credentials from a trusted identity remove the long-lived secret altogether.
```

```card
id: c-sec-credentials-order
front: Where can the AWS provider find credentials without them being in code?
back: Environment variables (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_PROFILE…), the shared credentials and config files (profiles, SSO), and the role of the machine or container it runs on.
```

```reflect
id: r-sec-credentials
prompt: How do the people on your team and your CI pipeline authenticate Terraform to AWS today? What would you change to remove long-lived keys?
answer: "A strong answer moves people to short-lived credentials — IAM Identity Center with `aws sso login`, or aws-vault — and the pipeline to an IAM role it assumes through OIDC federation, or to the role of the runner it runs on. Any remaining access keys get deactivated, and the provider blocks contain no credentials, at most an assume_role with a role ARN."
```
