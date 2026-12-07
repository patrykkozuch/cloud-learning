# A load-balanced web cluster

In the lesson you grew one server into a cluster behind a load balancer. Here the server half is
written for you, and you add the load balancer.

- `main.tf` looks up the newest Ubuntu image, the default VPC and its subnets with **data
  sources**. It also defines the servers: a security group, a launch template and an Auto
  Scaling group of two to four instances.
- `alb.tf` has the load balancer's security group and two half-finished resources.

```mermaid
flowchart LR
  users((Users)) -->|HTTP :80| alb[aws_lb + listener]
  alb -->|rule: every path| tg[aws_lb_target_group :8080]
  tg --> asg[aws_autoscaling_group]
```

1. Click **Init**, then **Plan**. Which values does the plan show as `(known after apply)`, and
   why can't Terraform know them yet?
2. In `alb.tf`, finish `aws_lb.web` and `aws_lb_listener.http`, then add the target group and
   the listener rule.
3. In `main.tf`, connect the Auto Scaling group to the target group and switch it to the load
   balancer's health checks.
4. In `outputs.tf`, output the load balancer's DNS name.
5. **Apply**, then **Run checks**. The load balancer takes about a minute to create.

:::note About the emulator
The emulator records instances and load balancers, but it runs no real servers. You can't open
the cluster in a browser here; the checks read the configuration back from the emulator's API.
On real AWS, this lab would cost money for every hour it runs.
:::

**Explore:**

- Run `terraform state list`. The data sources are listed too, as `data.…`.
- Run `terraform console` and try `data.aws_subnets.default.ids` and
  `length(data.aws_subnets.default.ids)`. Type `exit` to leave.
- Change `max_size` to 6 and plan. Is that an update in place (`~`) or a replacement (`-/+`)?
- Run `terraform graph -type=plan`. Find the edges from the Auto Scaling group to the target
  group, and from the target group to the VPC data source.
