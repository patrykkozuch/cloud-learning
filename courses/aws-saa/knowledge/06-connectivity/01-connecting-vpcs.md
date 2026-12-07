---
title: Connecting VPCs
minutes: 25
objectives:
  - Explain why VPC peering is not transitive and when it is still the best choice
  - Design hub-and-spoke routing with Transit Gateway route tables, associations and propagations
  - Expose single services across VPCs and accounts with AWS PrivateLink or Amazon VPC Lattice instead of routing whole networks
key_points:
  - VPC peering connects exactly two VPCs, needs non-overlapping CIDRs, and is not transitive; it has no bandwidth limit and no hourly charge
  - Transit Gateway is a Regional hub for thousands of VPCs and VPN/Direct Connect connections; route tables give segmentation
  - An attachment is associated with one Transit Gateway route table (where its traffic is routed) and can propagate into many (who learns its CIDRs)
  - Transit Gateway peering connects hubs across Regions; AWS Cloud WAN manages a global network from one policy
  - PrivateLink and VPC Lattice connect services, not networks — they work with overlapping CIDRs
pretest: [conn-peering-transitive, conn-tgw-many-vpcs]
labs: [transit-hub]
---

Sooner or later one VPC is not enough: environments, teams and accounts each get their own. The
next question is how they talk to each other — and how to stop them from talking when they
should not.

## VPC peering

A **VPC peering connection** joins two VPCs, in the same or different accounts and Regions, so
that they route to each other's private addresses.

- One peering connection per **pair** of VPCs; both sides add routes to the other's CIDR.
- CIDR blocks must **not overlap**.
- **Not transitive**: if A peers with B and B with C, A cannot reach C through B. There is no
  "edge-to-edge" routing either — A cannot use B's internet gateway, NAT gateway, VPN or Direct
  Connect.
- No bandwidth limit, no single point of failure, and no hourly charge (you pay data transfer
  across AZs or Regions). Within a Region, security groups can reference groups in the peer VPC.

Peering is ideal for a few VPCs with heavy traffic between them. With ten VPCs that all need to
talk, it takes 45 connections and 90 route table updates — that is where a hub takes over.

## AWS Transit Gateway

A **transit gateway** is a Regional, highly available router that you attach networks to:
VPCs, Site-to-Site VPN connections, Direct Connect gateways, other transit gateways (peering, also
across Regions), and SD-WAN appliances (Connect attachments). It scales to thousands of
attachments and supports **equal-cost multi-path (ECMP)** across VPN tunnels.

Routing happens in **transit gateway route tables**:

| Concept | Question it answers |
|---|---|
| **Association** | Which route table is used for traffic **coming from** this attachment? (exactly one) |
| **Propagation** | Which route tables automatically **learn** this attachment's CIDRs? (any number) |
| **Static route** | A CIDR you point at an attachment yourself — or at a **blackhole** to drop it |

With one route table that every attachment associates with and propagates into, everything
reaches everything. With several, you get **segmentation**: spokes that reach shared services but
not each other, or an inspection VPC that all traffic must cross.

```mermaid
flowchart LR
  subgraph tgw[Transit gateway]
    rtA[(Spokes route table<br/>learns: shared)]
    rtB[(Shared route table<br/>learns: prod, dev)]
  end
  prod[Prod VPC] -- associated --> rtA
  dev[Dev VPC] -- associated --> rtA
  shared[Shared services VPC] -- associated --> rtB
```

You pay per attachment per hour and per GB processed. VPCs still need routes in their own
route tables that point the remote CIDRs at the transit gateway, and a transit gateway attachment
should use a subnet in every AZ where you have workloads.

:::exam
"Hundreds of VPCs across many accounts must connect to each other and to on premises, with the
**least operational overhead**" → **Transit Gateway** (shared across accounts with AWS RAM).
"Two VPCs, lowest cost, highest throughput" → **VPC peering**. "VPCs in several Regions,
managed centrally with segments and policies" → **AWS Cloud WAN** (or Transit Gateway peering
between Regional hubs).
:::

```question
id: conn-tgw-segmentation
prompt: >-
  Development and production VPCs are attached to one transit gateway. Both must reach a shared
  services VPC, but development must never reach production. What should the network engineer configure?
choices:
  - text: Two transit gateway route tables — one associated with the dev and prod attachments that learns only the shared services routes, and one associated with shared services that learns both
    correct: true
  - text: One transit gateway route table with all attachments, and security groups in production that deny the development CIDR
    why: Security groups cannot deny, and routing would still allow the traffic.
  - text: VPC peering between development and production with no routes
    why: Peering is unrelated to the transit gateway's routing.
  - text: Network ACLs in the shared services VPC
    why: The shared VPC is not on the path between dev and prod.
explanation: Separate routing domains on the transit gateway keep spokes from learning each other's routes.
```

## Connecting services instead of networks

Routing whole networks together means non-overlapping addresses and broad reachability. Often
you only need **one service** to be reachable:

| Option | What it connects | Notes |
|---|---|---|
| **AWS PrivateLink** (endpoint service) | Consumers' interface endpoints → a provider's Network Load Balancer | One-way, works across accounts and with overlapping CIDRs |
| **Amazon VPC Lattice** | Services in a **service network** that many VPCs and accounts join | Application-layer (HTTP, HTTPS, gRPC, and TCP): routing by path or header, IAM **auth policies**, no VPC routing needed |
| **Shared VPC** (AWS RAM) | Accounts deploy into subnets of a central VPC | No connection at all — one network, many accounts |

```card
id: c-conn-assoc-vs-prop
front: Transit Gateway association vs propagation?
back: "Association: the one route table used for traffic from an attachment. Propagation: an attachment's CIDRs are learned by a route table (any number of them)."
```

```question
id: conn-peering-edge
prompt: >-
  VPC A is peered with VPC B. VPC B has a NAT gateway and a Site-to-Site VPN connection to the
  data center. Which statement is correct?
choices:
  - text: Instances in VPC A cannot use VPC B's NAT gateway or VPN connection through the peering connection
    correct: true
  - text: Instances in VPC A can reach the data center if VPC B's route table has a route to the VPN
    why: Peering does not support edge-to-edge routing.
  - text: Instances in VPC A can reach the internet through the NAT gateway if VPC A adds a 0.0.0.0/0 route to the peering connection
    why: Traffic through a peering connection cannot leave through the peer's gateways.
  - text: Peering connections are transitive within a single AWS account
    why: Peering is never transitive.
explanation: A peering connection only reaches resources in the peer VPC itself. Use a transit gateway to share VPN, Direct Connect or NAT egress.
```

```reflect
prompt: Your company has 4 VPCs today and expects 40 in two years, across 15 accounts, some with overlapping CIDRs inherited from acquisitions. How would you connect them?
answer: >-
  A transit gateway (shared through AWS RAM) for the VPCs with unique CIDRs, with route tables
  that separate environments and an inspection path where needed; it scales without a mesh of
  peering connections. Overlapping networks cannot be routed, so expose their services with
  PrivateLink or VPC Lattice instead (or re-address them, or use a private NAT gateway). Plan
  non-overlapping CIDRs with IPAM for every new VPC.
```
