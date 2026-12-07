---
title: Security groups, network ACLs and network firewalls
minutes: 30
objectives:
  - Compare stateful security groups with stateless network ACLs and use each where it fits
  - Chain security groups by reference to build least-privilege tiers
  - Record and analyze traffic with VPC Flow Logs
  - Choose between AWS Network Firewall, Gateway Load Balancer, DNS Firewall and VPC Block Public Access for wider controls
key_points:
  - Security groups are stateful, attach to network interfaces, and only allow; anything not allowed is denied
  - Network ACLs are stateless, attach to subnets, have numbered allow and deny rules, and need return traffic on ephemeral ports allowed explicitly
  - To block one specific IP address, use a network ACL deny rule (or AWS WAF for web traffic) — security groups cannot deny
  - Referencing a security group instead of CIDRs lets tiers follow instances as they scale
  - VPC Flow Logs record connection metadata (not packet contents) to CloudWatch Logs, S3 or Firehose
  - AWS Network Firewall adds stateful inspection, intrusion prevention and domain filtering for whole VPCs
pretest: [vpc-nacl-ephemeral, vpc-sg-reference]
labs: [vpc-security-layers]
---

Routing decides where packets **can** go; firewalls decide whether they **may**. A VPC gives you
two built-in layers — security groups and network ACLs — and managed services for deeper
inspection.

## Security groups

A **security group** is a virtual firewall attached to an elastic network interface (and so to
instances, load balancers, RDS databases, Lambda functions in a VPC, interface endpoints…).

- **Stateful**: if a request is allowed in, the response is allowed out automatically, and vice
  versa.
- **Allow rules only**. There is no deny; everything not allowed is denied.
- A new security group allows **no inbound** and **all outbound** traffic.
- Rules name a protocol, port range and a source or destination: a CIDR, a **prefix list**, or
  **another security group**.
- All rules are evaluated together; changes apply immediately. An interface can have several
  security groups (five by default).

**Referencing security groups** is the key design tool. "Allow 5432 from the `app` security
group" admits every instance that carries that group, wherever it is and however many there are —
no IP addresses to maintain when Auto Scaling adds instances.

```mermaid
flowchart LR
  internet((Internet)) -- "443" --> alb[ALB<br/>sg-alb: 443 from 0.0.0.0/0]
  alb -- "8080" --> app[EC2 instances<br/>sg-app: 8080 from sg-alb]
  app -- "5432" --> db[(RDS<br/>sg-db: 5432 from sg-app)]
```

## Network ACLs

A **network ACL** filters traffic at the **subnet** boundary. Every subnet has exactly one (the
VPC's default NACL, which allows everything, unless you associate another).

- **Stateless**: return traffic is evaluated separately, so you must allow it explicitly.
- **Allow and deny** rules, numbered and evaluated **in order, lowest first; the first match
  wins**. A final `*` rule denies anything unmatched.
- A **custom** NACL denies all traffic until you add rules.

Because NACLs are stateless, a server answering on port 443 sends its replies to the client's
**ephemeral port**. Allow outbound `1024-65535` (the range clients and NAT gateways may use)
toward the clients, and likewise allow inbound ephemeral ports for the replies to connections that
instances in the subnet start themselves.

| | Security group | Network ACL |
|---|---|---|
| Applies to | Network interfaces (instances, ALBs, RDS…) | Subnets |
| State | Stateful | Stateless |
| Rules | Allow only | Allow and deny |
| Evaluation | All rules together | In number order, first match wins |
| Default | Custom SG: no inbound, all outbound | Default NACL: allow all; custom NACL: deny all |
| Typical use | Least-privilege access between tiers | Coarse subnet guardrails, blocking specific addresses |

:::exam
"Block traffic from one malicious IP address" → a **network ACL deny rule** with a lower number
than the allow rules (or an **AWS WAF** IP set if the traffic is HTTP to an ALB, API Gateway or
CloudFront). Security groups cannot express a deny. And remember: an internet-facing ALB sees the
client's IP, but the instances behind it see the ALB's addresses, so blocking at the instances'
subnet does not work.
:::

```question
id: vpc-nacl-reply
prompt: >-
  A custom network ACL on a public subnet allows inbound TCP 443 from 0.0.0.0/0 and outbound TCP
  443 to 0.0.0.0/0. The web servers' security group allows inbound 443 from anywhere. Clients
  cannot load the website. What is the cause?
choices:
  - text: The network ACL does not allow outbound traffic to the clients' ephemeral ports (1024-65535)
    correct: true
  - text: The security group must also allow outbound 443 for the responses
    why: Security groups are stateful; responses are allowed automatically.
  - text: Network ACLs cannot be used on public subnets
    why: Any subnet can have a custom network ACL.
  - text: The network ACL rules must reference the security group
    why: NACL rules use CIDRs only; they cannot reference security groups.
explanation: >-
  Responses go back to the client's ephemeral source port, not to port 443. A stateless NACL
  must allow that outbound range explicitly.
```

## Seeing traffic: VPC Flow Logs

**VPC Flow Logs** capture metadata about IP traffic — source and destination address and port,
protocol, packets, bytes, and whether security groups and NACLs **ACCEPTED** or **REJECTED** it —
for a VPC, a subnet or a single network interface. They publish to **CloudWatch Logs**, **S3**
(cheap; query with Athena) or **Amazon Data Firehose**.

- They do not capture packet **contents** — use **Traffic Mirroring** to copy packets to an
  inspection appliance.
- Some traffic is never logged, such as requests to the Amazon DNS server, the instance metadata
  service and Amazon Time Sync.
- They are not real time: records arrive after an aggregation interval of 1 to 10 minutes.

A `REJECT` record for inbound traffic usually points at a security group or NACL; with NACLs,
look for an `ACCEPT` inbound followed by a `REJECT` outbound — the stateless return-traffic
mistake.

```card
id: c-vpc-sg-vs-nacl
front: Security group vs network ACL in one line each?
back: "Security group: stateful, allow-only, on network interfaces, all rules evaluated. Network ACL: stateless, allow and deny, on subnets, numbered rules with first match wins."
```

## Beyond security groups and NACLs

| Need | Service |
|---|---|
| Stateful inspection, intrusion prevention, allow lists of **domains** for outbound traffic, for whole VPCs | **AWS Network Firewall** — firewall endpoints in a dedicated subnet per AZ; route traffic through them. Centralize it in an inspection VPC behind Transit Gateway |
| Third-party firewall or IDS appliances, inserted transparently and scaled | **Gateway Load Balancer** (GENEVE on port 6081) with Gateway Load Balancer endpoints in the route path |
| Block DNS lookups of malicious or unapproved domains (DNS exfiltration) | **Route 53 Resolver DNS Firewall** |
| Guarantee that VPCs cannot reach or be reached from the internet, whatever the route tables say | **VPC Block Public Access**, enforceable across an organization with declarative policies |
| Manage firewall rules, WAF rules and security groups across many accounts | **AWS Firewall Manager** |
| Prove whether a path exists, or find unintended network access | **Reachability Analyzer**, **Network Access Analyzer** |
| HTTP-layer filtering (SQL injection, rate limits, bot control) | **AWS WAF** on CloudFront, ALB, API Gateway or AppSync |

:::tip
Replace bastion hosts with **AWS Systems Manager Session Manager**: shell access through IAM,
logged to CloudTrail and S3, with **no inbound port 22** open anywhere. In a VPC without internet
access, add interface endpoints for `ssm`, `ssmmessages` and `ec2messages`.
:::

```question
id: vpc-domain-filtering
prompt: >-
  Workloads in private subnets may only call a short list of external domains, such as a payment
  provider's API. All other outbound internet traffic must be blocked and logged. Which solution
  meets these requirements with the LEAST operational overhead?
choices:
  - text: Route outbound traffic through AWS Network Firewall with a stateful domain allow list
    correct: true
  - text: Security group outbound rules that allow the payment provider's domain name
    why: Security groups accept CIDRs, prefix lists and security groups, not domain names.
  - text: Network ACL rules for the provider's current IP addresses
    why: The provider's IPs can change, and NACLs do not log or understand domains.
  - text: A fleet of self-managed proxy instances behind a Network Load Balancer
    why: It can work, but it is far more to operate than a managed firewall.
explanation: Network Firewall filters by domain (TLS SNI and HTTP Host) and logs the decisions.
```

```reflect
prompt: A teammate proposes to stop using network ACLs entirely and rely on security groups only. When would you agree, and what would you keep NACLs for?
answer: >-
  For most traffic control, security groups are enough and easier: stateful, referenceable,
  least-privilege per tier. NACLs remain useful as a coarse, subnet-wide guardrail owned by a
  network team — for example making sure nothing but the app subnets can reach the data subnets
  even if someone opens a security group too widely — and for explicit denies, such as blocking a
  specific address range, which security groups cannot do.
```
