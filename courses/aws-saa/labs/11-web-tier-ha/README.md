# Make a web tier highly available

The shop's web application runs on a single EC2 instance. When that instance hung last month,
the site was down for two hours until someone noticed. The new design:

```mermaid
flowchart LR
  users((Users)) -->|HTTP :80| alb[ALB saa-web<br/>public subnets, 2 AZs]
  alb -->|":8080, health check /health"| tg[Target group saa-web]
  tg --> asg[Auto Scaling group saa-web<br/>private subnets, 2 AZs<br/>2-6 instances, CPU 50%]
```

| Requirement | How |
|---|---|
| Survive the loss of an AZ | Load balancer and instances in **two AZs** |
| Replace a server that stops answering, automatically | Auto Scaling group with **ELB health checks** on `/health` |
| Add servers when busy, remove them when quiet | **Target tracking** on average CPU, 2 to 6 instances |
| Deployments and scale-in do not cut requests off | **Deregistration delay** of 30 seconds (requests never take longer) |
| Servers are not reachable from the internet, and their credentials are protected | Private subnets, no public IPs, **IMDSv2 only** |

`network.tf` has the VPC with public and private subnets in two AZs. `web.tf` has the security
groups and a launch template. Complete the **TODOs** in `web.tf`, then **Init**, **Apply** (about
a minute) and **Run checks**.

:::note About the emulator
The emulator creates the load balancer, the group and its instances, but the instances run no
software, so you cannot open the URL. The checks read the configuration back. The emulator does
not report the scaling policy's `enabled` flag, so **Plan** keeps showing an in-place update for
`aws_autoscaling_policy`; on AWS it would show no changes. On AWS this lab costs money for every
hour the load balancer and instances run.
:::

**Explore:**

- `aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names saa-web --query 'AutoScalingGroups[0].Instances'`
  shows the instances and their AZs. Terminate one with
  `aws ec2 terminate-instances --instance-ids <id>` and describe the group again a little later.
- Change `instance_type` in the launch template to `t3.medium` and **Apply**. The group's
  `instance_refresh` block replaces instances gradually — with `min_healthy_percentage = 50`,
  how many can be out of service at a time?
- Real traffic would use HTTPS: an ACM certificate on a 443 listener, and a redirect action on
  port 80. Which resources would you add?
