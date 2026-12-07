---
title: VPC fundamentals
minutes: 25
objectives:
  - Choose VPC and subnet CIDR ranges that leave room to grow and do not overlap with other networks
  - Explain what makes a subnet public, and how route tables decide where traffic goes
  - Lay out public, application and data subnets across Availability Zones
  - Pick between public IPv4 addresses, Elastic IP addresses and IPv6 for internet-facing resources
key_points:
  - A VPC is Regional and spans every AZ in the Region; each subnet lives in exactly one AZ
  - IPv4 VPC and subnet blocks are between /16 and /28, and AWS reserves 5 addresses in every subnet
  - A subnet is public only because its route table sends 0.0.0.0/0 to an internet gateway
  - Route tables pick the most specific matching route; the local route for the VPC CIDR cannot be removed
  - Every public IPv4 address is billed by the hour, attached or not; IPv6 addresses are free
  - Plan non-overlapping CIDRs up front — peering, Transit Gateway and VPN routing all break on overlaps
pretest: [vpc-public-subnet, vpc-reserved-ips]
labs: [vpc-three-tier]
---

A **virtual private cloud (VPC)** is your own logically isolated network in a Region. You choose
its address range, cut it into subnets, and decide with route tables, gateways and firewalls what
can talk to what. Almost every architecture question on the exam has a VPC somewhere in it.

## Address ranges

When you create a VPC you give it an IPv4 **CIDR block** between **/16** (65,536 addresses) and
**/28** (16 addresses), normally from the private RFC 1918 ranges `10.0.0.0/8`,
`172.16.0.0/12` and `192.168.0.0/16`. You can add **secondary CIDR blocks** later if you run out,
and optionally an IPv6 block (Amazon-provided or your own).

Each **subnet** takes a slice of the VPC range, again between /16 and /28. AWS reserves **five
addresses in every subnet**: the first four and the last one. In `10.0.1.0/24`:

| Address | Reserved for |
|---|---|
| `10.0.1.0` | Network address |
| `10.0.1.1` | VPC router |
| `10.0.1.2` | Amazon DNS server (Route 53 Resolver) |
| `10.0.1.3` | Future use |
| `10.0.1.255` | Broadcast (not supported, but reserved) |

So a /24 gives 251 usable addresses, and a /28 only 11.

:::exam
Plan addresses before you build. VPC peering and Transit Gateway cannot route between
**overlapping** CIDRs, and neither can a VPN to an on-premises network that uses the same range.
Use large, non-overlapping blocks per VPC (for example a /16 each from `10.0.0.0/8`), and
consider Amazon VPC IP Address Manager (**IPAM**) to allocate and track them across accounts.
:::

## Subnets, AZs and route tables

A VPC spans every Availability Zone in its Region; a **subnet lives in exactly one AZ**. For high
availability you build each tier as one subnet per AZ, and spread instances, load balancers and
databases across them.

Every subnet is associated with one **route table** (the VPC's main route table unless you
associate another). Each route table starts with a **local route** for the VPC's CIDR, which
cannot be deleted: everything inside the VPC can reach everything else at the routing level, and
only firewalls (security groups and network ACLs) restrict it. For other destinations, the
**most specific matching route** wins.

| Route table | Destination | Target |
|---|---|---|
| Public | `10.0.0.0/16` | local |
| Public | `0.0.0.0/0` | internet gateway |
| App (AZ a) | `10.0.0.0/16` | local |
| App (AZ a) | `0.0.0.0/0` | NAT gateway in AZ a |
| Data | `10.0.0.0/16` | local |

An **internet gateway** (IGW) is a horizontally scaled, highly available component attached to
the VPC (one per VPC). A subnet is **public** if its route table sends `0.0.0.0/0` to an IGW;
otherwise it is private. An instance in a public subnet is reachable from the internet only if it
also has a **public IPv4 address** or an **Elastic IP address** — the IGW translates between that
public address and the instance's private address.

```mermaid
flowchart TB
  internet((Internet)) --- igw[Internet gateway]
  subgraph vpc[VPC 10.0.0.0/16]
    subgraph aza[AZ a]
      pa[Public 10.0.0.0/24<br/>ALB, NAT gateway]
      aa[App 10.0.10.0/24<br/>EC2]
      da[Data 10.0.20.0/24<br/>RDS primary]
    end
    subgraph azb[AZ b]
      pb[Public 10.0.1.0/24<br/>ALB, NAT gateway]
      ab[App 10.0.11.0/24<br/>EC2]
      db[Data 10.0.21.0/24<br/>RDS standby]
    end
  end
  igw --- pa & pb
```

The classic **three-tier layout** puts only the load balancer (and NAT gateways) in public
subnets, application servers in private subnets, and databases in private subnets with **no
route to the internet at all**.

```question
id: vpc-app-tier-placement
prompt: >-
  A web application runs on EC2 instances behind an Application Load Balancer. The instances must
  not be reachable from the internet, but users must reach the application. Where should the
  instances and the load balancer go?
choices:
  - text: The load balancer in public subnets in two AZs; the instances in private subnets in the same two AZs
    correct: true
  - text: The load balancer and the instances in public subnets, with security groups blocking direct access
    why: It can work, but the instances would have public routes and possibly public IPs; private subnets are the stronger, standard design.
  - text: The load balancer in a private subnet and the instances in public subnets
    why: An internet-facing load balancer needs public subnets; the instances should be the private part.
  - text: Both in a single public subnet, so that the load balancer can reach the instances
    why: The local route already lets every subnet reach every other; one subnet also means one AZ.
explanation: >-
  An internet-facing ALB lives in public subnets and forwards to targets by private IP, so the
  targets can sit in private subnets. Two AZs make both tiers highly available.
```

## Public addresses

| Option | What it is | When to use |
|---|---|---|
| **Auto-assigned public IPv4** | Assigned at launch from Amazon's pool (subnet setting), released when the instance stops | Short-lived public instances |
| **Elastic IP address** | A static public IPv4 address you allocate to your account and attach to an instance or ENI | A fixed address that must survive stop/start or move between instances |
| **IPv6** | Globally unique addresses, public by default; no NAT | Large fleets; use an **egress-only internet gateway** for outbound-only IPv6 |

Since February 2024, AWS charges for **every public IPv4 address** — in use or idle, Elastic or
auto-assigned — by the hour. Load balancers in many AZs, NAT gateways and idle Elastic IPs all
add up, which is another reason to keep workloads in private subnets and to adopt IPv6 where
possible.

:::tip
The **default VPC** in each Region (`172.31.0.0/16`, a public /20 subnet per AZ, an IGW) exists
for quick experiments. Production workloads belong in VPCs you design, usually from code.
:::

## DNS in a VPC

The Amazon DNS server (**Route 53 Resolver**) answers at the VPC base address plus two and at
`169.254.169.253`. Two VPC attributes control it: `enableDnsSupport` (resolution on) and
`enableDnsHostnames` (instances with public IPs get public DNS names). Both must be on for
private hosted zones and for **private DNS on interface endpoints** — a frequent root cause when
an endpoint "doesn't work".

```card
id: c-vpc-public-subnet
front: What makes a subnet public?
back: Its route table has a route for 0.0.0.0/0 (or ::/0) to an internet gateway. Instances also need a public IPv4 or Elastic IP (or IPv6) to be reachable.
```

```question
id: vpc-overlap
prompt: >-
  A company will connect a new VPC to its on-premises data center (192.168.0.0/16) over Site-to-Site
  VPN and to an existing VPC (10.0.0.0/16) with VPC peering. Which CIDR block should the new VPC use?
choices:
  - text: 10.1.0.0/16
    correct: true
  - text: 10.0.0.0/16, the same as the existing VPC, so that routes are identical
    why: Peering does not work between overlapping CIDRs.
  - text: 192.168.0.0/16, so that on-premises users recognize the addresses
    why: It overlaps the data center, so VPN routing would be ambiguous.
  - text: 0.0.0.0/0, to cover every possible address
    why: That is not a valid VPC CIDR; blocks must be between /16 and /28.
explanation: Pick a block that overlaps neither the peered VPC nor on-premises ranges.
```

```reflect
prompt: Your team plans one /24 VPC per application to "save addresses". What could go wrong in two years, and what would you propose instead?
answer: >-
  A /24 leaves room for only a few small subnets once you need several tiers in two or three AZs,
  plus endpoints and load balancers that consume addresses. Growing means secondary CIDRs and
  re-planning. Private address space is not scarce inside 10.0.0.0/8, so allocate generous,
  non-overlapping blocks (such as a /16 per VPC) from a central plan or IPAM.
```
