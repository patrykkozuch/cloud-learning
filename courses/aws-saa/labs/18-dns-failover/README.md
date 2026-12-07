# Fail over between Regions with Route 53

The shop runs in **us-east-1** and keeps a warm standby in **us-west-2**. Each Region's site sits
behind a Network Load Balancer with a static IP address (`192.0.2.10` and `198.51.100.10`). Today,
`www.saa-shop.example` points at the primary site with a one-hour TTL — if us-east-1 fails, the
shop is down until someone edits DNS, and resolvers keep the old answer for an hour.

```mermaid
flowchart LR
  users((Users)) --> r53{Route 53}
  r53 -->|PRIMARY while healthy| east[us-east-1<br/>192.0.2.10]
  r53 -. SECONDARY when unhealthy .-> west[us-west-2<br/>198.51.100.10]
  hc[Health check<br/>HTTPS /health] --> east
```

Requirements:

| Name | Behavior |
|---|---|
| `www.saa-shop.example` | Primary site while its `/health` endpoint passes over HTTPS; otherwise the standby. TTL of 60 seconds or less. |
| `saa-shop.example` (apex) | Same answers as `www` |
| `api.saa-shop.example` | 90% of answers to blue (`192.0.2.20`), 10% to green (`192.0.2.30`) |

Work in `dns.tf`:

1. Add an `aws_route53_health_check` for the primary site: `ip_address = local.primary_ip`,
   `type = "HTTPS"`, `resource_path = "/health"`, and an interval and failure threshold that mark
   the site unhealthy within 90 seconds.
2. Replace the simple `www` record with two records named `www.saa-shop.example`: one with
   `failover_routing_policy { type = "PRIMARY" }`, the primary IP and the health check; one with
   type `SECONDARY` and the standby IP. Each needs its own `set_identifier`.
3. Give both a TTL of 60 seconds.
4. Add an A record for `saa-shop.example` with an `alias` block that points at
   `www.saa-shop.example` in the same zone, with `evaluate_target_health = true`.
5. Replace the `api` record with two weighted records (`weighted_routing_policy`) for blue and
   green.
6. **Apply**, then **Run checks**.

:::note About the emulator
The emulator stores the zone, records and health check, but it does not probe endpoints or answer
DNS queries, so you can't watch a failover happen here. On AWS, a hosted zone costs $0.50 a month
and a health check about $0.50 to $0.75 a month. Also on AWS, the Apply that swaps the simple
records for failover and weighted ones can fail with a conflict if Terraform creates a new record
before it deletes the old one — Apply again and it completes.
:::

**Explore:**

- Why does the SECONDARY record not need its own health check here? When would you add one?
- Replace the failover records with **latency** records for both Regions, each with the health
  check of its site. How would the behavior differ for a user in Europe, and during an outage?
- After a successful canary, how would you move to 100% green — and roll back in seconds if
  needed?
