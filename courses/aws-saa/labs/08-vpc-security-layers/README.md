# Layer security groups and network ACLs

An audit of the shop's network found three problems: the app servers accept SSH from the whole
internet, the database may connect anywhere, and nobody can tell afterwards which connections
were attempted. Your job is to rebuild the firewall rules in layers:

```mermaid
flowchart LR
  internet((Internet)) -- "443" --> alb["saa-alb"]
  alb -- "8080" --> app["saa-app"]
  app -- "5432" --> db["saa-db"]
  subgraph data[Data subnets - NACL saa-data]
    db
  end
```

| Layer | Requirement |
|---|---|
| `saa-alb` security group | HTTPS from anywhere, out only to the app servers (done for you) |
| `saa-app` security group | Port 8080 **only from the load balancer's security group**. No SSH from the internet |
| `saa-db` security group | PostgreSQL (5432) **only from the app servers' security group**, and no outbound rules |
| `saa-data` network ACL | On both data subnets: PostgreSQL in from the two app subnets, the replies out to them, nothing else |
| Flow logs | All accepted and rejected traffic of the VPC, delivered to the `saa-vpc-flow-logs` bucket |

`network.tf` has the VPC and its subnets. Work in `security.tf`: fill in every **TODO**, and fix
the two rules that the audit flagged. Then **Init**, **Apply** and **Run checks**.

:::note About the emulator
The emulator stores security groups, network ACLs and flow logs but does not filter or log real
packets. The checks evaluate the rules the way AWS does — including the NACL's rule order and
its implicit deny — against a set of sample connections.
:::

**Explore:**

- `aws ec2 describe-security-groups --filters Name=group-name,Values=saa-db` shows the
  referenced group as a `UserIdGroupPairs` entry. What happens to this rule when Auto Scaling
  adds ten more app servers?
- Add an `ingress` rule numbered `90` that **denies** `10.30.11.0/24` on port 5432, plan and
  apply, then run the NACL check again. Which probe fails, and why does the number matter?
- Why does the data NACL need egress rules for ports 1024-65535 while the `saa-db` security
  group needs no egress rule at all?
