---
title: "Escape hatches: provisioners, external programs and actions"
minutes: 20
objectives:
  - Explain why provisioners are a last resort and what to use instead
  - Run scripts with terraform_data and provisioners when there is no alternative
  - Read data from an external program
  - Trigger day-two operations with actions
key_points:
  - "Provisioners (`local-exec`, `remote-exec`, `file`) run scripts during create or destroy; Terraform cannot plan, diff or undo what they do"
  - A failed creation-time provisioner taints the resource, so the next apply replaces it
  - "Prefer user data or cloud-init, machine images built with Packer, configuration management tools, or a provider resource"
  - "`terraform_data` with `triggers_replace` is the place for scripts that are not tied to one resource; it replaces `null_resource`"
  - "The `external` data source runs a program that returns JSON — a last resort for data no provider offers"
  - "Actions (Terraform 1.14) run provider-defined operations such as invoking a Lambda function, triggered from a resource's lifecycle or with `-invoke`"
pretest: [tf-provisioner-last-resort, tf-provisioner-taint]
labs: [capstone]
---

Declarative resources cover most needs. Occasionally you need to *do* something — run a script,
call a command, invalidate a cache — that no resource describes. Terraform has a few escape
hatches for that. Use them sparingly: everything they do is invisible to `plan`.

## Provisioners

A provisioner runs a script when a resource is created (or destroyed):

```hcl
resource "aws_instance" "web" {
  ami           = data.aws_ami.ubuntu.id
  instance_type = "t3.micro"
  key_name      = aws_key_pair.deployer.key_name

  # Runs on the machine running Terraform
  provisioner "local-exec" {
    command = "echo ${self.private_ip} >> inventory.txt"
  }

  # Runs on the new server, over SSH
  provisioner "remote-exec" {
    inline = ["sudo apt-get update", "sudo apt-get install -y nginx"]
  }

  connection {
    type        = "ssh"
    host        = self.public_ip
    user        = "ubuntu"
    private_key = file(pathexpand("~/.ssh/deployer"))
  }
}
```

- `local-exec` runs a command where Terraform runs; `remote-exec` runs commands on the resource
  over SSH or WinRM, configured with a `connection` block; `file` copies files to it.
- By default provisioners run at **creation** only. `when = destroy` runs one just before the
  resource is destroyed.
- `on_failure = continue` ignores errors; the default, `fail`, stops the apply.
- If a creation-time provisioner fails, the resource is marked **tainted**: it exists, but the next
  apply will replace it.

HashiCorp calls provisioners a **last resort**, for good reasons. Terraform cannot show in a plan
what a script will do, cannot detect drift in what it changed, and does not run it again when
the script changes. Remote execution also needs network access and credentials from wherever
Terraform runs. Better options, in rough order of preference:

1. **A provider resource or data source** for the thing you want — check the registry first.
2. **User data / cloud-init** to configure a server at boot, as in the web cluster lesson.
3. **Machine images** built with Packer, so servers start fully configured.
4. **Configuration management** tools such as Ansible, run as a separate step after Terraform.

## terraform_data

Some scripts belong to no particular resource: run database migrations, warm a cache. The built-in
`terraform_data` resource gives them a home and a way to decide when to run again:

```hcl
resource "terraform_data" "migrate" {
  triggers_replace = [var.app_version]

  provisioner "local-exec" {
    command = "./scripts/migrate.sh ${var.app_version}"
  }
}
```

When `var.app_version` changes, `terraform_data.migrate` is replaced and its provisioner runs
again. It replaces the older `null_resource` from the `null` provider, and needs no provider at
all. (A moved block can migrate existing `null_resource`s to it.)

## The external data source

If a value can only come from a script, the `external` data source runs a program and reads JSON
from its output:

```hcl
data "external" "git" {
  program = ["bash", "${path.module}/scripts/git-info.sh"]
}

# git-info.sh must print a JSON object of strings, for example
#   {"commit": "3f2a9c1", "branch": "main"}

locals {
  commit = data.external.git.result.commit
}
```

The program runs on every plan, must be installed wherever Terraform runs (including CI), and
returns only flat string values. Treat it as a last resort too.

## Actions

Terraform 1.14 added **actions**: operations that providers define for things that are not
resources — invoking a Lambda function, invalidating a CloudFront cache, publishing a message,
stopping an instance. An `action` block configures one, and a resource's lifecycle can trigger it:

```hcl
action "aws_sns_publish" "announce" {
  config {
    topic_arn = aws_sns_topic.deploys.arn
    message   = "Deployed version ${var.app_version}"
  }
}

resource "terraform_data" "release" {
  input = var.app_version

  lifecycle {
    action_trigger {
      events  = [after_create, after_update]
      actions = [action.aws_sns_publish.announce]
    }
  }
}
```

Unlike a provisioner, an action appears in the plan ("Actions: 1 to invoke"), and it is
implemented by the provider rather than a shell script. You can also run one on demand, without
changing any resources:

```bash
terraform apply -invoke=action.aws_sns_publish.announce
```

```question
id: tf-provisioner-alternative
prompt: Every new server needs a package installed and a config file written when it boots. Which approach is preferred over a remote-exec provisioner?
choices:
  - text: User data (cloud-init) on the launch template, or a machine image built with the package already installed
    correct: true
  - text: A local-exec provisioner that runs SSH commands
    why: That is still a provisioner, with the same problems.
  - text: A check block
    why: Checks verify things; they do not configure anything.
  - text: Running the commands by hand after apply
explanation: Boot-time configuration and pre-built images work for every instance, including ones an Auto Scaling group launches later.
```

```card
id: c-esc-provisioners
front: Why are provisioners a last resort?
back: Their effects are invisible to plan, are not tracked in state, cannot be diffed or undone, and need network access and credentials. A failed creation-time provisioner taints the resource.
```

```reflect
id: r-esc-choose
prompt: After each deployment, your team clears a CDN cache by running a CLI command by hand. How would you automate that with Terraform, and why that way?
answer: "Use an action, such as aws_cloudfront_create_invalidation, triggered by the resource that represents the deployment (after_create and after_update), or invoked with terraform apply -invoke. It shows in the plan and is implemented by the provider. If no action exists for the CDN, a terraform_data resource with triggers_replace on the release version and a local-exec provisioner is the fallback."
```
