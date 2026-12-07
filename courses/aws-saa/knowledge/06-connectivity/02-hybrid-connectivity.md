---
title: Hybrid connectivity
minutes: 30
objectives:
  - Compare AWS Site-to-Site VPN and AWS Direct Connect on setup time, bandwidth, latency, encryption and cost
  - Design Direct Connect for high and maximum resiliency, with VPN as a backup
  - Encrypt traffic over Direct Connect with MACsec or an IPsec VPN
  - Resolve DNS names between on premises and VPCs with Route 53 Resolver endpoints
key_points:
  - Site-to-Site VPN is quick to set up and encrypted, runs over the internet, and has two tunnels per connection for redundancy
  - A VPN tunnel carries up to 1.25 Gbps, or 5 Gbps with large bandwidth tunnels on Transit Gateway or Cloud WAN; ECMP across tunnels adds more
  - Direct Connect is a private, consistent connection (dedicated 1–400 Gbps, hosted 50 Mbps–25 Gbps) that takes weeks to provision and is not encrypted by default
  - Private VIFs reach VPCs, transit VIFs reach transit gateways, public VIFs reach public AWS endpoints; a Direct Connect gateway spans Regions
  - For resilience, use connections at two Direct Connect locations; a Site-to-Site VPN is the low-cost backup
  - Inbound Resolver endpoints let on premises resolve AWS private names; outbound endpoints with forwarding rules do the reverse
pretest: [conn-dx-encryption, conn-vpn-backup]
---

Most companies keep a data center or offices for years after moving to AWS. Hybrid
connectivity links them privately, and the exam expects you to weigh speed of setup, bandwidth,
consistency, encryption, resilience and cost.

## AWS Site-to-Site VPN

A **Site-to-Site VPN** connection is an IPsec connection over the internet between a **customer
gateway** (your router or firewall on premises) and a **virtual private gateway** (attached to
one VPC) or a **transit gateway**.

- Set up in **minutes to hours**, encrypted, cheap (per connection hour plus data transfer out).
- Every connection has **two tunnels** to different AWS endpoints for redundancy; configure both.
- A tunnel carries up to **1.25 Gbps**. On a transit gateway or Cloud WAN you can choose
  **large bandwidth tunnels** with up to **5 Gbps**, and use **ECMP** across several connections
  for more.
- Routing is static or dynamic with **BGP** (preferred: automatic failover between tunnels).
- **Accelerated VPN** sends traffic through AWS Global Accelerator edge locations for more
  consistent performance over long distances (on transit gateway attachments).

Throughput and latency depend on the internet path, so a VPN is great to start with, for
low-volume traffic, and as a **backup** — not for steady, latency-sensitive gigabits.

**AWS Client VPN** is something else: a managed OpenVPN service for **individual users'
devices** to reach VPCs, authenticated with certificates, Active Directory or SAML.

## AWS Direct Connect

**AWS Direct Connect** (DX) is a private network connection from your router to AWS at a **Direct
Connect location**, bypassing the internet.

| | Dedicated connection | Hosted connection |
|---|---|---|
| Speeds | 1, 10, 100 or 400 Gbps | 50 Mbps to 25 Gbps |
| Ordered from | AWS | An AWS Direct Connect Partner |
| Setup | Weeks to months (physical cross-connect) | Often faster, still not instant |

Logical **virtual interfaces (VIFs)** run over the connection:

- **Private VIF** → a virtual private gateway (one VPC) or a **Direct Connect gateway**, which
  reaches VPCs in many Regions.
- **Transit VIF** → a Direct Connect gateway associated with **transit gateways**, to reach many
  VPCs through them.
- **Public VIF** → public AWS endpoints (S3, DynamoDB, public IPs) over the private link.

:::warning
Direct Connect traffic is private but **not encrypted**. When encryption in transit is
required, use **MACsec** on dedicated connections (layer 2, at supported locations and speeds),
or run an **IPsec Site-to-Site VPN over Direct Connect** (over a public VIF, or a private IP VPN
over a transit VIF).
:::

### Resiliency

A single connection at one location is a single point of failure. AWS describes these models:

| Model | Design | For |
|---|---|---|
| Development and test | One connection, often with a VPN backup | Non-critical workloads |
| **High resiliency** | One connection at each of **two** DX locations | Critical workloads |
| **Maximum resiliency** | **Two** connections at each of **two** DX locations (separate devices) | Most critical workloads |

A **Site-to-Site VPN as backup** for a Direct Connect connection is the low-cost answer when the
backup may be slower. Several connections at one location can be bundled into a **link
aggregation group (LAG)** for more bandwidth, but a LAG does not protect against the loss of
the location. **SiteLink** sends traffic between your own DX locations over the AWS backbone,
without entering a Region.

```mermaid
flowchart LR
  dc[Data center] -- "DX connection 1" --> loc1[DX location A]
  dc -- "DX connection 2" --> loc2[DX location B]
  dc -. "Site-to-Site VPN (backup)" .-> internet((Internet))
  loc1 --> dxgw[Direct Connect gateway]
  loc2 --> dxgw
  internet -.-> tgw
  dxgw -- "transit VIF" --> tgw[Transit gateway] --> vpcs[VPCs in the Region]
```

```question
id: conn-dx-timeline
prompt: >-
  A company needs a private, consistent 10 Gbps connection between its data center and AWS for
  a migration that starts in nine months. Until then, it needs encrypted connectivity within a
  week for a small pilot. Which approach meets both needs?
choices:
  - text: Set up a Site-to-Site VPN now for the pilot, and order a dedicated Direct Connect connection for the migration
    correct: true
  - text: Order a dedicated Direct Connect connection and use it for the pilot next week
    why: A dedicated connection usually takes weeks to months to provision.
  - text: Use Site-to-Site VPN for both, increasing the number of tunnels for the migration
    why: VPN over the internet does not give consistent private bandwidth.
  - text: Use AWS Client VPN for the pilot and the migration
    why: Client VPN is for individual users, not site-to-site traffic.
explanation: VPN is quick to set up and encrypted; Direct Connect gives consistent bandwidth but takes time to provision.
```

## Hybrid DNS

Each VPC resolves names with **Route 53 Resolver**, which also answers for private hosted zones.
On-premises DNS servers cannot query it directly, and it does not know your corporate zones, so
Resolver offers **endpoints**:

| Direction | Feature | Example |
|---|---|---|
| On premises → AWS | **Inbound endpoint** (IP addresses in your VPC that your DNS servers forward to) | Data center servers resolve `db.internal.example.com` in a private hosted zone |
| AWS → on premises | **Outbound endpoint** with **forwarding rules** for specific domains | EC2 instances resolve `corp.example.com` from the corporate DNS servers |

Rules can be shared with other accounts through AWS RAM, so one set of endpoints serves the whole
organization.

```card
id: c-conn-dx-encryption
front: How do you encrypt traffic over AWS Direct Connect?
back: MACsec on supported dedicated connections (layer 2), or an IPsec Site-to-Site VPN over the Direct Connect connection. DX itself is private but unencrypted.
```

```question
id: conn-resolver-outbound
prompt: >-
  Applications on EC2 instances in a VPC must resolve hostnames in the domain corp.example.com,
  which is served by DNS servers in the company's data center. The data center is connected over
  Direct Connect. What should the solutions architect configure?
choices:
  - text: A Route 53 Resolver outbound endpoint and a forwarding rule for corp.example.com that targets the on-premises DNS servers
    correct: true
  - text: A Route 53 Resolver inbound endpoint
    why: Inbound endpoints serve queries that come from on premises into AWS.
  - text: A private hosted zone named corp.example.com with copies of the records
    why: Copies go stale; the data center remains the source of truth.
  - text: A DHCP options set that points instances at the on-premises DNS servers only
    why: Instances would lose resolution of AWS private names and endpoints.
explanation: Outbound endpoints forward selected domains from the VPC to DNS servers on premises.
```

```reflect
prompt: A bank asks for connectivity to AWS that is private, encrypted, survives the loss of a Direct Connect location, and stays within budget. Sketch the design and the trade-offs you would explain.
answer: >-
  Two dedicated Direct Connect connections at two different DX locations (high resiliency), each
  on its own customer router, terminating on a Direct Connect gateway with transit VIFs to a
  transit gateway. MACsec where the locations and port speeds support it, otherwise IPsec VPN over
  DX. Maximum resiliency (two connections per location) costs more; a Site-to-Site VPN backup over
  the internet is cheaper but slower and less consistent if both DX paths fail.
```
