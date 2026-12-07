---
title: Types, expressions and functions
minutes: 25
objectives:
  - Use primitive, collection and structural types, including optional object attributes
  - Write conditional, index, splat and template expressions
  - Pick the right built-in function and try it in `terraform console`
key_points:
  - "Primitive types are string, number and bool; collections are list(T), set(T) and map(T); structural types are object({...}) and tuple([...])"
  - "Sets are unordered and hold unique values, so you cannot index them; convert with `tolist()` or iterate with `for_each`"
  - "`optional(type, default)` makes an object attribute optional and can supply a default"
  - "`cond ? a : b` is the only conditional expression; since Terraform 1.12 `&&` and `||` short-circuit"
  - Terraform has many built-in functions but no user-defined ones; providers can ship their own functions, called as `provider::<name>::<function>`
  - "`terraform console` evaluates expressions against your configuration and state — the fastest way to learn functions"
pretest: [tf-types-set-index, tf-func-merge]
---

Variables become really useful once they can carry structured data: a list of subnets, a map of
tags, an object describing a whole service. This lesson covers the type system, the expression
syntax and the built-in functions you will use daily.

## Types

| Kind | Types | Example value |
|---|---|---|
| Primitive | `string`, `number`, `bool` | `"eu-west-1"`, `3`, `true` |
| Collection (one element type) | `list(T)`, `set(T)`, `map(T)` | `["a", "b"]`, `toset(["a"])`, `{ Team = "web" }` |
| Structural (mixed types) | `object({...})`, `tuple([...])` | `{ name = "api", port = 8080 }`, `["a", 1]` |
| Anything | `any` | Terraform infers a type from the value |

```hcl
variable "services" {
  type = map(object({
    port     = number
    replicas = optional(number, 2)     # optional, defaults to 2
    public   = optional(bool, false)
    tags     = optional(map(string), {})
  }))
}
```

A caller can now write `services = { api = { port = 8080 } }` and get `replicas = 2`,
`public = false` and `tags = {}` filled in. `optional()` keeps complex variables easy to use.

Some differences matter in practice:

- **list versus set.** Lists are ordered and allow duplicates; sets are unordered and unique.
  You can write `var.names[0]` for a list but not for a set — a set has no positions.
  `for_each` accepts sets (and maps), which is why you will often see `toset(var.names)`.
- **map versus object.** Every value in a `map(string)` is a string; an object's attributes each
  have their own type.
- **Conversion.** Terraform converts automatically where it can: `"5"` to `5`, `"true"` to
  `true`, a tuple to a list. Explicit functions exist too: `tostring`, `tonumber`, `tolist`,
  `toset`, `tomap`.
- **null** means "unset". Passing `null` to a resource argument is the same as leaving it out,
  which makes `null` useful in conditional expressions.

```question
id: tf-types-optional
prompt: "A variable has type `object({ name = string, size = optional(string, \"small\") })`. A caller passes `{ name = \"api\" }`. What is `var.x.size`?"
choices:
  - text: "`\"small\"`"
    correct: true
  - text: "`null`"
    why: That would be the case for `optional(string)` with no default.
  - text: An error, because `size` is missing
    why: "`optional()` makes the attribute optional."
  - text: "`\"\"` (an empty string)"
explanation: "`optional(type, default)` fills in the default when the caller omits the attribute."
```

## Expressions

```hcl
locals {
  is_prod       = var.environment == "prod"
  instance_type = local.is_prod ? "m7g.large" : "t4g.small"          # conditional
  first_subnet  = var.subnet_ids[0]                                   # index
  team          = var.tags["Team"]                                    # map lookup
  all_ids       = aws_instance.web[*].id                              # splat
  greeting      = "Hello, ${var.name}!"                               # interpolation
  safe_name     = var.name != null && length(var.name) > 0            # logical operators
}
```

- **Arithmetic and comparison**: `+ - * / %`, `== != < <= > >=`.
- **Logical**: `&& || !`. Since Terraform 1.12 they **short-circuit**, so the right-hand side of
  `var.name != null && length(var.name) > 0` is not evaluated when the name is null. In older
  versions both sides were always evaluated, and `length(null)` failed.
- **Conditional**: `condition ? true_value : false_value` is the only "if" expression. Both
  results should have the same type.
- **Splat**: `aws_instance.web[*].id` is shorthand for a `for` expression that collects one
  attribute from every element of a list.
- **Templates**: `${...}` interpolates; heredocs (`<<-EOT`) hold multi-line strings; template
  directives such as `%{ if }` and `%{ for }` appear in the Loops module.

## Built-in functions

Terraform ships with more than a hundred functions. You cannot define your own in HCL, though
since Terraform 1.8 providers can contribute functions, called as `provider::<name>::<function>`.
The ones worth knowing by heart:

| Category | Functions |
|---|---|
| Strings | `format`, `join`, `split`, `replace`, `lower`, `upper`, `trimspace`, `substr`, `startswith` |
| Collections | `length`, `concat`, `merge`, `flatten`, `contains`, `keys`, `values`, `lookup`, `zipmap`, `distinct`, `one`, `range`, `coalesce` |
| Type conversion | `tostring`, `tonumber`, `tolist`, `toset`, `tomap`, `try`, `can`, `sensitive`, `nonsensitive` |
| Encoding | `jsonencode`, `jsondecode`, `yamlencode`, `yamldecode`, `base64encode`, `base64decode` |
| Files | `file`, `templatefile`, `fileexists`, `filebase64` (with `path.module` for the module's folder) |
| Network | `cidrsubnet`, `cidrhost`, `cidrnetmask` |
| Time and IDs | `timestamp`, `formatdate`, `uuid` — both `timestamp` and `uuid` return a new value on every run |

A few in action:

```hcl
locals {
  tags      = merge(local.common_tags, { Name = "web" })     # later maps win on key clashes
  team      = lookup(var.tags, "Team", "unknown")            # default when the key is missing
  subnet    = cidrsubnet("10.0.0.0/16", 8, 2)                # "10.0.2.0/24"
  port      = try(var.settings.port, 8080)                   # fallback when the lookup fails
  policy    = jsonencode({ Version = "2012-10-17", Statement = [] })
  user_data = templatefile("${path.module}/init.sh.tftpl", { port = local.port })
}
```

`templatefile` renders a file with variables, which keeps long scripts and JSON documents out of
your `.tf` files. `${path.module}` makes the path relative to the module's own folder, wherever
Terraform is run from.

```question
id: tf-func-cidrsubnet
prompt: What does `cidrsubnet("10.0.0.0/16", 8, 2)` return?
choices: ["`\"10.0.2.0/24\"`", "`\"10.0.0.2/24\"`", "`\"10.2.0.0/16\"`", "`\"10.0.8.0/22\"`"]
answer: A
explanation: It adds 8 bits to the /16 prefix, giving /24 networks, and picks network number 2 — `10.0.2.0/24`.
```

:::tip Try it in the console
`terraform console` opens a prompt that evaluates any expression against your configuration and
state: `merge({a = 1}, {a = 2})`, `cidrsubnet("10.0.0.0/16", 4, 15)`, `var.environment`,
`aws_s3_bucket.logs.arn`. Use it whenever you are unsure what a function returns.
:::

```card
id: c-cfg-try-can
front: "`try()` versus `can()`?"
back: "`try(a, b, ...)` returns the first argument that evaluates without an error. `can(expr)` returns true or false depending on whether the expression succeeds — handy in validation conditions."
```

```reflect
id: r-cfg-types
prompt: Why declare a precise type like `map(object({ port = number, public = optional(bool, false) }))` instead of `type = any`?
answer: A precise type documents what the module expects, rejects mistakes (a string port, a misspelled attribute) at plan time with a clear error, and fills in defaults for optional attributes. With `any`, mistakes surface later as confusing errors deep inside resources, or not at all.
```
