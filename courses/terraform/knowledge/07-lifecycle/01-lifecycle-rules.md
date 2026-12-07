---
title: Lifecycle rules and zero-downtime deployment
minutes: 25
objectives:
  - Read when a change is an update in place and when it forces replacement
  - Use create_before_destroy, prevent_destroy, ignore_changes, replace_triggered_by and destroy
  - Force a one-off replacement with -replace
  - Roll out a new launch template to an Auto Scaling group without downtime
key_points:
  - "Changing an argument the API cannot update in place forces replacement; by default Terraform destroys the old object first (`-/+`)"
  - "`create_before_destroy = true` creates the replacement first (`+/-`); names must not collide, so use `name_prefix` or generated names"
  - "`prevent_destroy = true` fails any plan that would destroy the resource, but does not survive deleting the resource block"
  - "`ignore_changes` stops Terraform from reverting chosen attributes that other systems manage"
  - "`replace_triggered_by` replaces a resource when another resource changes; `terraform apply -replace=ADDRESS` forces one replacement (it replaced `terraform taint`)"
  - "`destroy = false` makes Terraform forget, rather than delete, the object on destroy or replacement; deleting the resource block still destroys it"
pretest: [tf-lifecycle-cbd, tf-prevent-destroy]
---

Most of the time Terraform decides on its own how to make reality match your code. The
`lifecycle` block, which every resource accepts, lets you change those decisions.

## Update in place or replace

Some changes can be made to a live object: tags, an instance's security groups, a queue's
retention period. The plan shows them as updates (`~`). Others cannot — the API offers no way to
rename an S3 bucket or change an instance's AMI — so the object has to be **replaced**, and the
plan marks the argument responsible:

```text
  # aws_instance.web must be replaced
-/+ resource "aws_instance" "web" {
      ~ ami = "ami-0aa1…" -> "ami-0bb2…" # forces replacement
      ~ id  = "i-0123…" -> (known after apply)
    }
```

By default Terraform **destroys first, then creates** (`-/+`), because many names must be unique.
For a server behind a load balancer, that means a gap with no server.

## create_before_destroy

```hcl
resource "aws_launch_template" "web" {
  name_prefix   = "web-"
  image_id      = data.aws_ami.ubuntu.id
  instance_type = var.instance_type

  lifecycle {
    create_before_destroy = true
  }
}
```

Now the replacement is created first, and the old object is destroyed only once the new one
exists (`+/-` in the plan). The catch is **names**: for a moment both objects exist, so a fixed
name would collide. Use `name_prefix` (AWS adds a unique suffix) or include something that changes
with each version in the name. Terraform also applies create_before_destroy to the resources this
one depends on, so the whole chain is replaced in a safe order.

```question
id: tf-cbd-name-conflict
prompt: "You add `create_before_destroy = true` to a security group with a fixed `name = \"web\"`, then change a setting that forces replacement. The apply fails. Why?"
choices:
  - text: The new group is created while the old one still exists, and AWS rejects a second group with the same name
    correct: true
  - text: Security groups do not support lifecycle blocks
  - text: create_before_destroy only works with count
  - text: The old group must be deleted manually first
    why: That defeats the purpose. Use `name_prefix` so the two groups get different names.
explanation: With create_before_destroy, old and new objects exist side by side for a while, so their names must differ.
```

## Zero-downtime deployment of a cluster

Replacing a launch template does not touch the servers already running in an Auto Scaling group:
they keep the old version until they are replaced. To roll a change out, let the group replace
its instances gradually with an **instance refresh**:

```hcl
resource "aws_autoscaling_group" "web" {
  name                = var.cluster_name
  min_size            = var.min_size
  max_size            = var.max_size
  vpc_zone_identifier = data.aws_subnets.default.ids
  target_group_arns   = [aws_lb_target_group.web.arn]
  health_check_type   = "ELB"

  launch_template {
    id      = aws_launch_template.web.id
    version = aws_launch_template.web.latest_version
  }

  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 50
    }
  }
}
```

When `apply` changes the launch template version, AWS starts a rolling refresh: it replaces
instances in batches and keeps at least half of the capacity healthy behind the load balancer the
whole time. Users notice nothing. (An older technique, still seen in the wild, gives the group a
name that changes with each launch template version and sets create_before_destroy on the group,
so a whole new group comes up and passes health checks before the old one is removed.)

## prevent_destroy

```hcl
resource "aws_s3_bucket" "state" {
  bucket = "acme-terraform-state"

  lifecycle {
    prevent_destroy = true
  }
}
```

Any plan that would destroy this bucket — `terraform destroy`, or a change that forces
replacement — now fails with an error. Use it for things that are expensive to lose: state
buckets, databases, encryption keys. Know its limits: if someone deletes the whole resource
block, the setting disappears with it, and it cannot stop deletion outside Terraform.

## ignore_changes

Sometimes another system legitimately changes a resource: scaling policies change an Auto Scaling
group's desired capacity, a security tool adds tags. Without help, every plan would try to put
those values back. Tell Terraform to leave them alone:

```hcl
resource "aws_autoscaling_group" "web" {
  # ...
  desired_capacity = 2

  lifecycle {
    ignore_changes = [desired_capacity]
  }
}
```

Terraform still uses the value when it creates the resource, but ignores differences afterwards —
including changes you make to that argument in code. Map elements can be listed individually, such
as `ignore_changes = [tags["LastScanned"]]` on a resource with a `tags` map. `ignore_changes = all`
ignores every attribute, which is rarely what you want.

```question
id: tf-ignore-changes-when
prompt: An Auto Scaling policy keeps changing a group's desired capacity, and every plan proposes to set it back to the value in code. What fixes this?
choices:
  - text: "`lifecycle { ignore_changes = [desired_capacity] }` on the group"
    correct: true
  - text: "`lifecycle { prevent_destroy = true }`"
    why: That stops destruction, not updates.
  - text: Remove `desired_capacity` from state with `terraform state rm`
    why: "`state rm` forgets the whole resource, not one attribute."
  - text: Run plans with `-refresh=false`
    why: That hides the drift on this run only, and risks planning with stale data.
explanation: ignore_changes lists attributes that something other than Terraform is allowed to manage.
```

## replace_triggered_by

Sometimes a resource must be replaced when something *else* changes — for example, servers that
read a configuration file only at boot:

```hcl
resource "terraform_data" "app_config" {
  input = var.app_config_version
}

resource "aws_instance" "app" {
  # ...

  lifecycle {
    replace_triggered_by = [terraform_data.app_config]
  }
}
```

`replace_triggered_by` accepts references to **resources** or their attributes, not variables —
which is why the version goes through `terraform_data`, a built-in resource that just stores a
value. When `var.app_config_version` changes, `terraform_data.app_config` is updated, and that
change makes Terraform replace the instance. The plan says "will be replaced due to changes in
replace_triggered_by".

### Forcing a replacement once

To replace a resource that is broken in a way Terraform cannot see — a server with a corrupted
disk — without changing code:

```bash
terraform apply -replace="aws_instance.app"
```

This replaced the older `terraform taint` command, which marked the resource in state without
showing you a plan first.

## destroy = false

In recent Terraform versions, a resource can say that its objects must never be deleted by
Terraform:

```hcl
resource "aws_s3_bucket" "audit" {
  bucket = "acme-audit-logs"

  lifecycle {
    destroy = false
  }
}
```

When `terraform destroy` would delete the object, Terraform **forgets** it instead, leaving it in
the cloud. When a change forces replacement, Terraform creates the new object and forgets the old
one. The plan says so:

```text
 # aws_s3_bucket.audit must be replaced, but the existing object will not be destroyed
 # (destroy = false is set in the configuration)
./+ resource "aws_s3_bucket" "audit" {
```

Unlike prevent_destroy, the plan does not fail. Like prevent_destroy, the setting lives in the
resource block: delete the block and Terraform plans an ordinary destroy. To stop managing an
object without deleting it, use a `removed` block, covered in the next lesson. And note the flip
side — forgotten objects keep costing money until someone deletes them.

```card
id: c-life-rules
front: Name the lifecycle arguments and what each does.
back: "`create_before_destroy` (replacement first), `prevent_destroy` (fail plans that destroy), `ignore_changes` (leave listed attributes alone), `replace_triggered_by` (replace when a referenced resource changes), `destroy = false` (forget instead of delete), plus `precondition` and `postcondition` blocks."
```

```reflect
id: r-life-protect
prompt: Your team's production database is managed by Terraform. Which lifecycle settings would you consider for it, and what risk does each address?
answer: "prevent_destroy, so neither terraform destroy nor an accidental replacement can delete it — keeping in mind it does not help if the block is deleted. ignore_changes for attributes changed outside Terraform, such as storage that grows automatically, so plans do not fight them. Possibly destroy = false, so that terraform destroy or a forced replacement leaves the old database in place instead of deleting it. And create_before_destroy is usually not an option for a database, so check every plan for '# forces replacement'."
```
