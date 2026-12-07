# Build a three-tier network across two AZs

A new web application needs its network. The design review agreed on the classic three tiers,
each in two Availability Zones:

| Tier | Subnets | Route for `0.0.0.0/0` | Holds |
|---|---|---|---|
| Public | `10.20.0.0/24`, `10.20.1.0/24` | Internet gateway | Load balancer, NAT gateways |
| App | `10.20.10.0/24`, `10.20.11.0/24` | NAT gateway **in the same AZ** | Application servers |
| Data | `10.20.20.0/24`, `10.20.21.0/24` | None | Databases |

```mermaid
flowchart TB
  internet((Internet)) --- igw[Internet gateway]
  subgraph vpc[saa-three-tier 10.20.0.0/16]
    subgraph a[us-east-1a]
      pa[public-a] --> nata[NAT gateway a]
      aa[app-a] -- "0.0.0.0/0" --> nata
      da[data-a]
    end
    subgraph b[us-east-1b]
      pb[public-b] --> natb[NAT gateway b]
      ab[app-b] -- "0.0.0.0/0" --> natb
      db[data-b]
    end
  end
  igw --- pa & pb
```

`main.tf` already has the address plan in `locals`, the VPC and the complete public tier.

1. Click **Init**, then **Plan**, and read the public tier. `for_each = local.azs` creates one
   subnet per entry: `aws_subnet.public["a"]` and `aws_subnet.public["b"]`. Find where
   `each.key` and `each.value` are used.
2. Add `aws_subnet.app` the same way, with CIDRs from `local.app_cidrs`, the tag
   `Tier = "app"` and **no** `map_public_ip_on_launch`.
3. Add an `aws_eip` (with `domain = "vpc"`) and an `aws_nat_gateway` per AZ. Place each NAT
   gateway in the public subnet of **its** AZ: `subnet_id = aws_subnet.public[each.key].id`.
4. Add one `aws_route_table` per AZ with a `0.0.0.0/0` route to the NAT gateway of the same AZ
   (`nat_gateway_id`), and an `aws_route_table_association` per AZ for the app subnets.
5. Add `aws_subnet.data` (tag `Tier = "data"`) and one `aws_route_table` with **no** `route`
   blocks, associated with both data subnets.
6. **Apply**, then **Run checks**. Add outputs for the new subnets in `outputs.tf` if you like.

:::note About the emulator
The emulator records the VPC, subnets, gateways and routes, but no packets flow. On AWS, each
NAT gateway and its Elastic IP cost money every hour, so a lab like this would cost a few dollars
a day — remember **Destroy** when you practice on a real account.
:::

**Explore:**

- Run `terraform state list | grep nat`. How many NAT gateways are there, and what would one
  shared NAT gateway save — and risk?
- `aws ec2 describe-route-tables --filters Name=tag:Name,Values=saa-app-a --query 'RouteTables[0].Routes'`
  shows the local route that every table has. Why can't you delete it?
- Change `azs` to three AZs (add `c = "us-east-1c"` and the CIDRs) and run **Plan**. How many
  resources does one more AZ add?
