---
title: count and for_each
minutes: 25
objectives:
  - Create several copies of a resource with count and refer to them
  - Explain why removing an item from a count list can replace other resources
  - Create resources from a set or map with for_each and refer to them by key
  - Choose between count and for_each, and loop over modules
key_points:
  - "`count = N` creates N instances addressed `resource[0]` … `resource[N-1]`; `count.index` is the current index"
  - Instances created with count are identified by position, so removing an item from the middle of a list shifts the rest and replaces them
  - "`for_each` takes a map or a set of strings and creates one instance per key, addressed `resource[\"key\"]`, with `each.key` and `each.value`"
  - With for_each, removing an item only removes that instance
  - The value of count and the keys of for_each must be known at plan time, and a block cannot use both
  - Both work on module blocks too
pretest: [tf-count-index, tf-foreach-types]
---

HCL has no `for` statement like a general-purpose language. Instead, two meta-arguments turn one
block into many: **`count`** and **`for_each`**. Both work on resources, data sources and module
blocks.

## count

`count` is the simplest loop: create this many copies.

```hcl
resource "aws_iam_user" "example" {
  count = 3
  name  = "neo.${count.index}"
}
```

`count.index` holds the current index, from `0`, so this creates `neo.0`, `neo.1` and `neo.2`.
A list variable makes it more useful:

```hcl
variable "user_names" {
  type    = list(string)
  default = ["neo", "trinity", "morpheus"]
}

resource "aws_iam_user" "example" {
  count = length(var.user_names)
  name  = var.user_names[count.index]
}
```

With `count` set, the block no longer describes one resource but a **list of instances**. Their
addresses carry the index — `aws_iam_user.example[0]` — and so do references:

```hcl
output "first_arn" {
  value = aws_iam_user.example[0].arn
}

output "all_arns" {
  value = aws_iam_user.example[*].arn # splat: the arn of every instance
}
```

### The catch: instances are identified by position

Remove `"trinity"` from the middle of the list and look at the plan:

```text
  # aws_iam_user.example[1] will be updated in-place
  ~ resource "aws_iam_user" "example" {
      ~ name = "trinity" -> "morpheus"
    }

  # aws_iam_user.example[2] will be destroyed
  - resource "aws_iam_user" "example" {
      - name = "morpheus"
    }
```

Terraform does not see "trinity was removed". It sees index 1 now holding `morpheus` and index 2
gone, so it **renames** trinity to morpheus and **deletes** the original morpheus. For users that
means lost credentials; for resources that cannot be renamed in place — a database, a queue — it
means replacement and lost data.

```question
id: tf-count-remove-middle
prompt: "A resource uses `count = length(var.names)` with `names = [\"a\", \"b\", \"c\"]`. You remove `\"a\"`. Which instances does the plan change?"
choices:
  - text: All three — index 0 and 1 change to "b" and "c", and index 2 is destroyed
    correct: true
  - text: Only index 0 is destroyed
    why: That is what for_each would do; count identifies instances by position.
  - text: None, because Terraform matches instances by name
  - text: All three are destroyed and recreated in a new order
explanation: Removing an item shifts every later item down one index. Use for_each when items can be added or removed.
```

## for_each

`for_each` loops over a **set of strings** or a **map**, creating one instance per key:

```hcl
resource "aws_iam_user" "example" {
  for_each = toset(var.user_names)
  name     = each.value
}
```

Inside the block, `each.key` is the current key and `each.value` its value (for a set, both are
the element). Instances are now identified by **key**:

```text
aws_iam_user.example["morpheus"]
aws_iam_user.example["neo"]
aws_iam_user.example["trinity"]
```

Remove `"trinity"` now and the plan destroys exactly one instance, `aws_iam_user.example["trinity"]`,
and leaves the others alone.

A list cannot be used directly — it may contain duplicates and its order is meaningless as an
identity — so convert it with `toset()`. A map is used as it is, which lets each instance carry
its own settings:

```hcl
variable "queues" {
  type = map(object({
    retention_seconds = number
    fifo              = bool
  }))
  default = {
    orders  = { retention_seconds = 345600, fifo = true }
    reports = { retention_seconds = 86400, fifo = false }
  }
}

resource "aws_sqs_queue" "this" {
  for_each = var.queues

  name                      = each.value.fifo ? "${each.key}.fifo" : each.key
  fifo_queue                = each.value.fifo
  message_retention_seconds = each.value.retention_seconds
}
```

A resource with `for_each` is a **map of instances**, keyed like its input:

```hcl
output "queue_urls" {
  value = { for name, queue in aws_sqs_queue.this : name => queue.url }
}

output "orders_arn" {
  value = aws_sqs_queue.this["orders"].arn
}
```

(The `for` expression in the first output is the subject of the next lesson.)

```question
id: tf-foreach-list
prompt: "What happens with `for_each = var.subnet_names` when the variable's type is `list(string)`?"
choices:
  - text: Validation fails; convert it with `toset(var.subnet_names)` or use a map
    correct: true
  - text: Terraform loops over the list, keyed by index
    why: That is how count behaves. for_each accepts only maps and sets of strings.
  - text: Terraform uses the first element only
  - text: It works, but the plan shows a deprecation warning
explanation: Sets and maps give every instance a stable key that does not depend on position.
```

## Rules for both

- **Known at plan time.** Terraform must know how many instances to plan, so `count` and the
  keys of `for_each` cannot depend on values that are only known after apply, such as the ID of a
  resource that does not exist yet. Build them from variables, locals and data that already exist.
  (For_each *values* may be unknown; only the keys must be known.)
- **Not both.** A block can use `count` or `for_each`, not both.
- **No sensitive values in for_each.** The keys become part of resource addresses, which are
  shown everywhere, so for_each rejects sensitive values. If the keys really are not secret, wrap
  the value in `nonsensitive()`.

## Loops over modules

Since modules accept the same meta-arguments, one block can create several module instances:

```hcl
module "queue" {
  source   = "./modules/queue"
  for_each = toset(["orders", "billing", "shipping"])

  name = each.key
}
```

Their resources are addressed `module.queue["orders"].aws_sqs_queue.main`, and outputs are read
the same way: `module.queue["orders"].url`.

## count or for_each?

| Use | When |
|---|---|
| `count` | You want *N* identical copies, or to switch something on or off (`count = var.enabled ? 1 : 0`, next lessons) |
| `for_each` | Each instance is a distinct, named thing — users, queues, buckets — that may be added or removed independently |

Switching an existing resource from `count` to `for_each` changes every address
(`[0]` → `["neo"]`). Add `moved` blocks so Terraform moves the existing objects instead of
replacing them:

```hcl
moved {
  from = aws_iam_user.example[0]
  to   = aws_iam_user.example["neo"]
}
```

```card
id: c-loop-each-count
front: What do `count.index`, `each.key` and `each.value` hold?
back: "`count.index`: the instance's index, from 0. `each.key`: the map key or set element. `each.value`: the map value (for a set, the same as the key)."
```

```reflect
id: r-loop-count-vs-foreach
prompt: Explain to a colleague why a list of IAM users created with count can make Terraform rename or delete users nobody touched, and how for_each avoids it.
answer: "count identifies instances by position. Removing a name from the middle of the list shifts every later name to a lower index, so Terraform plans to change those instances to the new names and to delete the last index. for_each identifies instances by key — the user name — so removing one name only removes that instance."
```
