---
title: for expressions and dynamic blocks
minutes: 25
objectives:
  - Transform and filter lists and maps with for expressions
  - Flatten nested collections into a map for for_each
  - Loop inside strings with template directives
  - Generate repeated nested blocks with dynamic blocks
key_points:
  - "`[for x in coll : f(x)]` builds a list and `{for k, v in coll : k => f(v)}` builds a map; add `if cond` to filter"
  - "A map result needs unique keys; `...` after the value groups duplicates into lists"
  - "`flatten()` plus a for expression turns nested data into a flat map that for_each can use"
  - "String directives `%{ for } … %{ endfor }` and `%{ if } … %{ endif }` loop and branch inside strings; `~` strips the whitespace next to them"
  - "A `dynamic \"<block>\"` block repeats a nested block: `for_each` gives the items and `content` the body; the iterator is named after the block unless you set `iterator`"
pretest: [tf-for-expr-map, tf-dynamic-iterator]
labs: [for-each]
---

`count` and `for_each` repeat whole resources. Often you need to loop over **values** instead —
turn a list of names into ARNs, a map of settings into tags — or repeat a **nested block** inside
one resource. That is what for expressions and dynamic blocks are for.

## for expressions

A for expression transforms one collection into another, much like a list comprehension in
Python:

```hcl
variable "names" {
  type    = list(string)
  default = ["neo", "trinity", "morpheus"]
}

output "upper_names" {
  value = [for name in var.names : upper(name)]
  # ["NEO", "TRINITY", "MORPHEUS"]
}

output "short_upper_names" {
  value = [for name in var.names : upper(name) if length(name) < 5]
  # ["NEO"]
}
```

The brackets decide what you get back: `[ … ]` produces a list (strictly, a tuple), `{ … }`
produces a map (an object), with `=>` separating key and value. Looping over a map gives you the
key and the value; looping over a list can give you the index:

```hcl
variable "roles" {
  type = map(string)
  default = {
    neo      = "hero"
    trinity  = "love interest"
    morpheus = "mentor"
  }
}

output "bios" {
  value = [for name, role in var.roles : "${name} is the ${role}"]
  # ["morpheus is the mentor", "neo is the hero", "trinity is the love interest"]
}

output "upper_roles" {
  value = { for name, role in var.roles : upper(name) => upper(role) }
  # { MORPHEUS = "MENTOR", NEO = "HERO", TRINITY = "LOVE INTEREST" }
}

output "numbered" {
  value = [for i, name in var.names : "${i}: ${name}"]
  # ["0: neo", "1: trinity", "2: morpheus"]
}
```

Maps are always iterated in **lexical order of their keys** — notice that `morpheus` comes first.

A map result needs **unique keys**. If two items produce the same key, Terraform stops with
"Duplicate object key" — unless you add `...` after the value, which **groups** the values into
lists:

```hcl
variable "users" {
  default = [
    { name = "ana", team = "web" },
    { name = "bo", team = "data" },
    { name = "cy", team = "web" },
  ]
}

output "by_team" {
  value = { for u in var.users : u.team => u.name... }
  # { data = ["bo"], web = ["ana", "cy"] }
}
```

### for expressions over resources

Resources created with `count` are lists, so the splat expression works:
`aws_iam_user.example[*].arn`. Resources created with `for_each` are maps; use a for expression
or `values()`:

```hcl
output "queue_arns" {
  value = { for name, q in aws_sqs_queue.this : name => q.arn }
}

output "queue_arn_list" {
  value = values(aws_sqs_queue.this)[*].arn
}
```

```question
id: tf-for-expr-type
prompt: "`var.ports` is `{ http = 80, https = 443 }`. What does `[for name, port in var.ports : port]` return?"
choices:
  - text: "A list: `[80, 443]`"
    correct: true
  - text: "A map: `{ http = 80, https = 443 }`"
    why: Square brackets always produce a list. A map needs `{ }` and `=>`.
  - text: "A list of names: `[\"http\", \"https\"]`"
  - text: An error, because you cannot loop over a map with square brackets
explanation: The brackets around a for expression decide the result type, whatever the input is.
```

### Nested loops with flatten

`for_each` needs one flat map, but data is often nested — say, networks that each have several
subnets. Build a flat list of objects with nested for expressions and `flatten()`, then turn it
into a map with a unique key per item:

```hcl
variable "networks" {
  default = {
    app  = { subnets = ["10.0.1.0/24", "10.0.2.0/24"] }
    data = { subnets = ["10.1.1.0/24"] }
  }
}

locals {
  subnets = flatten([
    for net_name, net in var.networks : [
      for cidr in net.subnets : {
        key     = "${net_name}-${cidr}"
        network = net_name
        cidr    = cidr
      }
    ]
  ])
}

resource "aws_subnet" "this" {
  for_each = { for s in local.subnets : s.key => s }

  vpc_id     = aws_vpc.this[each.value.network].id
  cidr_block = each.value.cidr
}
```

The keys are `app-10.0.1.0/24`, `app-10.0.2.0/24` and `data-10.1.1.0/24` — stable names, so adding a
subnet never disturbs the others. (`setproduct()` is the tool when you need every combination of
two lists.)

## Loops inside strings

**String directives** bring loops and conditions into string templates:

```hcl
output "csv" {
  value = "%{ for name in var.names }${name}, %{ endfor }"
  # "neo, trinity, morpheus, "
}

output "csv_without_trailing_comma" {
  value = "%{ for i, name in var.names }${name}%{ if i < length(var.names) - 1 }, %{ endif }%{ endfor }"
  # "neo, trinity, morpheus"
}
```

In multi-line heredocs, a `~` inside a directive's braces **strips** the whitespace and newline on
that side, so the directive lines do not leave blank lines behind:

```hcl
output "bullets" {
  value = <<EOT
%{ for name in var.names ~}
- ${name}
%{ endfor ~}
EOT
  # "- neo\n- trinity\n- morpheus\n"
}
```

Directives are powerful but hard to read. For a simple list, `join(", ", var.names)` does the job;
for larger text, keep the template in its own file and render it with `templatefile()`.

## dynamic blocks

Some arguments are nested blocks — `ingress` in a security group, `tag` in an Auto Scaling group,
`setting` in an Elastic Beanstalk environment. To repeat one of them for each item in a
collection, use a `dynamic` block:

```hcl
variable "ingress_ports" {
  type    = map(number)
  default = { http = 80, https = 443 }
}

resource "aws_security_group" "web" {
  name = "web"

  dynamic "ingress" {
    for_each = var.ingress_ports

    content {
      description = ingress.key
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }
}
```

- The label (`"ingress"`) is the type of nested block to generate.
- `for_each` takes any collection — a list, set or map.
- Inside `content`, the **iterator** is named after the label: `ingress.key` and `ingress.value`.
  For a list, the key is the index. Set `iterator = rule` to call it `rule` instead — useful when
  dynamic blocks are nested.
- Dynamic blocks cannot generate meta-argument blocks such as `lifecycle` or `provisioner`.

Use them sparingly. A configuration full of dynamic blocks is hard to read, and for many
resources a separate resource with `for_each` is cleaner — security group rules, for example, can
be `aws_vpc_security_group_ingress_rule` resources with `for_each = var.ingress_ports`, which also
lets callers of a module add rules of their own.

```question
id: tf-dynamic-content
prompt: "Inside `dynamic \"setting\" { for_each = var.settings  content { … } }`, how do you refer to the current item's value?"
choices:
  - text: "`setting.value`"
    correct: true
  - text: "`each.value`"
    why: "`each` belongs to resource-level for_each. A dynamic block's iterator is named after its label."
  - text: "`var.settings.value`"
  - text: "`content.value`"
explanation: "Set `iterator = s` to use `s.value` instead."
```

```card
id: c-loop-for-syntax
front: How do you write a for expression that builds a list, a map, a filtered list and a grouped map?
back: "List: `[for x in c : f(x)]`. Map: `{for k, v in c : k => f(v)}`. Filter: add `if cond` at the end. Group duplicates: `{for x in c : x.key => x.value...}`."
```

```reflect
id: r-loop-dynamic
prompt: When would you use a dynamic block, and when a separate resource with for_each? Give one example of each.
answer: "A dynamic block fits a nested block that only exists inside its parent resource, such as `tag` blocks in an Auto Scaling group or `setting` blocks in an Elastic Beanstalk environment. Where the provider offers a separate resource — security group rules, routes, IAM policy attachments — a resource with for_each is usually clearer, gives each item its own address and lets other code add items too."
```
