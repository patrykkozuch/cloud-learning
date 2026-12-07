# Three regions, one configuration

Some data must stay in the EU, a greeting should be served from two regions, and the Sydney
office wants a parameter of its own. One configuration can reach all three regions.

```mermaid
flowchart LR
  subgraph cfg[One configuration]
    default["provider aws<br/>us-east-1"]
    eu["provider aws (alias eu)<br/>eu-west-1"]
  end
  default --> home["/multiregion/home"]
  eu --> euonly["/multiregion/eu-only"]
  default --> gp["module.greeting: primary"]
  eu --> gr["module.greeting: replica"]
  syd["/multiregion/sydney<br/>region = ap-southeast-2"]
```

1. In `providers.tf`, add the `eu` alias for `eu-west-1`.
2. In `modules/replicated-param/main.tf`, declare the two configurations the module expects.
3. In `main.tf`, add the EU data source and parameter, the `greeting` module call that maps
   the module's `aws.primary` and `aws.replica`, and the Sydney parameter with its own
   `region` argument.
4. In `outputs.tf`, add the `regions` output.
5. **Init**, **Plan** and **Apply**, then **Run checks**.

**Explore:**

- Run `terraform providers`. It shows which provider configurations the module requires.
- Read a parameter from each region in the terminal:
  `aws ssm get-parameter --name /multiregion/greeting --region eu-west-1`. Then try the same
  with `/multiregion/eu-only` in `us-east-1`.
- Remove `providers = { ... }` from the module block and validate. What does Terraform say?
  Put it back.
- When would you choose separate configurations, with separate state, for each region instead?
  Think about the blast radius of a mistake and about who may change which region.
