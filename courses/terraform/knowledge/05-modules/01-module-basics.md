---
title: Module basics
minutes: 25
objectives:
  - Explain root and child modules
  - Turn a configuration into a module with inputs, locals and outputs
  - Call a module from several environments and build on its outputs
  - Avoid the file-path, inline-block and provider-block gotchas
key_points:
  - Any folder of `.tf` files is a module; the folder you run Terraform in is the root module, and the modules it calls are child modules
  - "A `module` block calls a child module: `source` says where the code is and the other arguments set its input variables"
  - "Variables are the module's inputs, outputs its only public values (`module.<name>.<output>`), and locals its private constants"
  - Run `terraform init` after adding a module or changing its source
  - "Inside modules, build file paths with `path.module`, prefer separate resources to inline blocks, and leave provider configuration to the root module"
pretest: [tf-module-what, tf-module-output]
labs: [module-basics]
---

In the Workflow module you built a load-balanced web cluster. Now you want a staging copy and a
production copy. Copying the files into two folders works for a day — then every fix has to be
made twice, and the copies drift apart. In a programming language you would put the code in a
function and call it twice. In Terraform, you put it in a **module**.

## Every configuration is a module

A Terraform module is simply **a folder of `.tf` files**. You have been writing modules all
along: the folder you run `terraform` in is the **root module**. A root module can call other
modules, called **child modules**, which can call modules of their own.

A common layout keeps reusable modules apart from the root modules that deploy them:

```text
modules/
  services/
    webserver-cluster/      # child module: the reusable code
      main.tf
      variables.tf
      outputs.tf
live/
  stage/
    services/
      webserver-cluster/    # root module: deploys the cluster to staging
        main.tf
  prod/
    services/
      webserver-cluster/    # root module: deploys it to production
        main.tf
```

Move the cluster's code into `modules/services/webserver-cluster` and remove the `provider`
block from it — the root module configures providers (more on that below). Then call it:

```hcl
# live/stage/services/webserver-cluster/main.tf
provider "aws" {
  region = "eu-west-1"
}

module "webserver_cluster" {
  source = "../../../../modules/services/webserver-cluster"
}
```

`source` is the only required argument. Whenever you add a `module` block or change its source,
run `terraform init`: Terraform has to install the module before it can plan. (Local modules are
read in place; modules from other sources are downloaded into `.terraform/modules`.)

```question
id: tf-module-init
prompt: You add a new `module` block to a configuration and run `terraform plan`. What happens?
choices:
  - text: Plan fails and asks you to run `terraform init`, because the module is not installed yet
    correct: true
  - text: Plan downloads the module automatically
    why: Only init installs modules (and providers).
  - text: Plan ignores the new module until the next apply
  - text: Plan succeeds only if the module is in the public registry
explanation: Init installs providers, modules and the backend. Rerun it whenever any of them changes.
```

## Inputs

Apply the module in staging and production as it is, and both copies fight over the same names:
both try to create a load balancer called `web` and a security group called `web-instance`.
Anything that has to differ between callers becomes an **input variable** of the module:

```hcl
# modules/services/webserver-cluster/variables.tf
variable "cluster_name" {
  description = "Name used for all the cluster's resources"
  type        = string
}

variable "instance_type" {
  description = "EC2 instance type for the servers"
  type        = string
  default     = "t3.micro"
}

variable "min_size" {
  description = "Minimum number of servers"
  type        = number
}

variable "max_size" {
  description = "Maximum number of servers"
  type        = number
}
```

Inside the module, use them in place of the hard-coded values — `name = var.cluster_name` for the
load balancer, `name = "${var.cluster_name}-instance"` for the security group, and so on. The
caller sets them as arguments of the `module` block:

```hcl
# live/prod/services/webserver-cluster/main.tf
module "webserver_cluster" {
  source = "../../../../modules/services/webserver-cluster"

  cluster_name  = "webservers-prod"
  instance_type = "m5.large"
  min_size      = 2
  max_size      = 10
}
```

Variables keep their usual rules: those without a default are required, types and validation are
checked, and descriptions document the module's interface. A module **cannot see its caller's
variables** — everything it needs must be passed in explicitly.

## Locals

Some values are not meant to be configurable — the port the load balancer listens on, the
"any protocol" value `-1`, the CIDR block for "everywhere". As variables, callers could override
them by accident. Make them **locals**, which are private to the module:

```hcl
locals {
  http_port    = 80
  any_port     = 0
  any_protocol = "-1"
  tcp_protocol = "tcp"
  all_ips      = ["0.0.0.0/0"]
}
```

## Outputs

A module's resources are private. The caller can read only what the module exposes as
**outputs**:

```hcl
# modules/services/webserver-cluster/outputs.tf
output "alb_dns_name" {
  description = "Domain name of the load balancer"
  value       = aws_lb.web.dns_name
}

output "asg_name" {
  description = "Name of the Auto Scaling group"
  value       = aws_autoscaling_group.web.name
}
```

The root module refers to them as `module.<module name>.<output name>`, and can pass them on as
its own outputs:

```hcl
output "alb_dns_name" {
  value = module.webserver_cluster.alb_dns_name
}
```

Outputs also let callers **build on** a module without changing it. Production needs more servers
during office hours; staging does not. Production's root module adds the schedules next to the
module call, using the `asg_name` output:

```hcl
resource "aws_autoscaling_schedule" "scale_out_in_morning" {
  scheduled_action_name  = "scale-out-during-business-hours"
  autoscaling_group_name = module.webserver_cluster.asg_name
  min_size               = 2
  max_size               = 10
  desired_capacity       = 10
  recurrence             = "0 9 * * *"
}
```

```question
id: tf-module-resource-ref
prompt: "The root module contains `module \"network\" { source = \"./modules/network\" }`, and the module creates `aws_vpc.main`. How can the root module use the VPC's ID?"
choices:
  - text: Add `output "vpc_id" { value = aws_vpc.main.id }` to the module and reference `module.network.vpc_id`
    correct: true
  - text: Reference `module.network.aws_vpc.main.id` directly
    why: A module's resources are not visible to its caller — only its outputs are.
  - text: Reference `aws_vpc.main.id`, because the module's resources join the root module
    why: Each module has its own namespace.
  - text: Declare a variable `vpc_id` in the root module
explanation: Outputs are a module's public interface — like a function's return values.
```

## Where modules live in state

Resources inside a module get the module's name as a prefix in their address, and nested modules
chain the prefixes:

```text
$ terraform state list
aws_autoscaling_schedule.scale_out_in_morning
module.webserver_cluster.aws_autoscaling_group.web
module.webserver_cluster.aws_lb.web
module.webserver_cluster.aws_security_group.instance
```

Module blocks accept the meta-arguments `count`, `for_each`, `depends_on` and `providers`, so one
block can create several copies of a module — `module.queue["orders"]`, `module.queue["billing"]`.
The Loops module covers this.

## Module gotchas

### File paths

Paths in Terraform are relative to the **current working directory** — the folder you ran
`terraform` in. Inside a module that is almost never what you want:

```hcl
# Breaks as soon as the module is called from another folder
user_data = templatefile("user-data.sh", { server_port = var.server_port })

# Works wherever the module is called from
user_data = templatefile("${path.module}/user-data.sh", { server_port = var.server_port })
```

| Expression | Folder |
|---|---|
| `path.module` | The module that contains the expression |
| `path.root` | The root module |
| `path.cwd` | The current working directory (usually the same as `path.root`) |

### Inline blocks

Several AWS resources can be configured either with **inline blocks** or with **separate
resources** — security group rules, route table routes, IAM role policies. If the module uses
inline blocks:

```hcl
resource "aws_security_group" "alb" {
  name = "${var.cluster_name}-alb"

  ingress {
    from_port   = local.http_port
    to_port     = local.http_port
    protocol    = local.tcp_protocol
    cidr_blocks = local.all_ips
  }
}
```

...a caller who needs one extra rule — say, a test port in staging — cannot add it. Mixing
separate rule resources with inline blocks on the same group makes them overwrite each other.
Inside modules, prefer the separate resources and export the group's ID:

```hcl
resource "aws_security_group" "alb" {
  name = "${var.cluster_name}-alb"
}

resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.alb.id
  from_port         = local.http_port
  to_port           = local.http_port
  ip_protocol       = local.tcp_protocol
  cidr_ipv4         = "0.0.0.0/0"
}

output "alb_security_group_id" {
  value = aws_security_group.alb.id
}
```

Now staging can add `aws_vpc_security_group_ingress_rule.testing` pointing at
`module.webserver_cluster.alb_security_group_id`.

### Provider blocks

Reusable modules should declare which providers they need in `required_providers`, but **not
configure them** with `provider` blocks. Configuration — region, credentials, assumed roles —
belongs to the root module, which passes providers down. A module with its own `provider` block
cannot be used with `count`, `for_each` or `depends_on`, and removing it from a configuration
leaves Terraform unable to destroy its resources. The Providers module shows how to pass several
provider configurations into a module.

```question
id: tf-module-path
prompt: "A module reads a script with `file(\"scripts/init.sh\")`. It works when you run Terraform inside the module's folder, but fails when a root module elsewhere calls it. What is the fix?"
choices:
  - text: "Use `file(\"${path.module}/scripts/init.sh\")`"
    correct: true
  - text: "Use `file(\"${path.root}/scripts/init.sh\")`"
    why: "`path.root` is the caller's root module, which has no `scripts/` folder."
  - text: Copy the script into every root module
  - text: Pass the script's absolute path as a variable
    why: That works on one machine and breaks on every other one.
explanation: Relative paths resolve against the working directory; `path.module` anchors them to the module's own folder.
```

```card
id: c-mod-interface
front: What are a module's inputs, outputs and private values?
back: "Inputs: `variable` blocks, set as arguments of the `module` block. Outputs: `output` blocks, read as `module.<name>.<output>`. Private values: locals and resources, invisible to the caller."
```

```reflect
id: r-mod-interface
prompt: You are turning the web cluster into a module. Which values would you make variables, which locals, and which outputs — and why?
answer: "Variables: everything that must differ between callers — the cluster name (so names do not collide), instance type, minimum and maximum size, maybe the server port. Locals: fixed internals such as port 80 on the load balancer, the any-protocol value and 0.0.0.0/0, so callers cannot change them by accident. Outputs: whatever callers need to use or extend the cluster — the load balancer's DNS name, the Auto Scaling group's name, the security group IDs."
```
