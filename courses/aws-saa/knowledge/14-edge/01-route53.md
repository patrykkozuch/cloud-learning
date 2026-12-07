---
title: DNS and traffic routing with Route 53
minutes: 30
objectives:
  - Choose between public and private hosted zones, and between alias and CNAME records
  - Pick a Route 53 routing policy for latency, failover, location, canary and compliance needs
  - Design active-passive and active-active failover with health checks
  - Explain why failover should rely on health checks rather than on editing records during an outage
key_points:
  - A public hosted zone answers internet queries; a private hosted zone answers only inside the VPCs associated with it
  - Alias records point at AWS resources, work at the zone apex, follow IP changes automatically, and queries to AWS resources are free
  - Routing policies — simple, weighted, latency, failover, geolocation, geoproximity, IP-based and multivalue answer — can be combined in a tree of records
  - Health checks remove unhealthy answers; private resources are checked through a CloudWatch alarm
  - Short TTLs make changes reach users quickly but increase the number of queries
pretest: [r53-alias-apex, r53-latency]
labs: [dns-failover]
---

## Hosted zones and records

Route 53 is AWS's DNS service. It registers domains, hosts the records for them, and checks the
health of endpoints. It is a **global** service: its name servers answer from edge locations
around the world, and its answering is designed for 100% availability.

A **hosted zone** holds the records for one domain:

- A **public hosted zone** answers queries from the internet. After you create it, point the
  domain's registrar at the four name servers Route 53 assigns (the zone's **NS** record).
- A **private hosted zone** answers only for the VPCs you associate with it, possibly in other
  accounts. The VPCs need `enableDnsSupport` and `enableDnsHostnames`. The same name can exist in
  a public and a private zone (**split-horizon** DNS): `api.example.com` resolves to a public load
  balancer from the internet and to an internal one inside the VPC.

Common record types are **A** (IPv4 address), **AAAA** (IPv6), **CNAME** (another name), **MX**
(mail servers), **TXT** (text, such as domain verification), **NS** and **SOA** (the zone itself)
and **CAA** (which certificate authorities may issue certificates for the domain). Each record has
a **TTL**: how long resolvers may cache the answer.

### Alias records

An **alias** is a Route 53 extension that points a name at an AWS resource: a load balancer, a
CloudFront distribution, an API Gateway API, an S3 website endpoint, a VPC interface endpoint,
Global Accelerator, or another record in the same zone.

| | Alias record | CNAME record |
|---|---|---|
| Zone apex (`example.com`) | Allowed | Not allowed by the DNS standard |
| Targets | AWS resources and records in the zone | Any domain name |
| When the target's IP addresses change | Answers follow automatically | Resolvers follow the extra name lookup |
| Query charges | Free for queries to AWS resources | Charged like other queries |
| TTL | The target's | Your own |

```question
id: r53-apex-cloudfront
prompt: >-
  A company serves its website from a CloudFront distribution and wants visitors who type
  example.com, without www, to reach it too. What should the solutions architect create in the
  example.com hosted zone?
choices:
  - text: An A record for example.com that is an alias for the distribution
    correct: true
  - text: A CNAME record for example.com that points to the distribution's domain name
    why: A CNAME can't exist at the zone apex, next to the zone's SOA and NS records.
  - text: An A record for example.com with the IP addresses of the distribution
    why: CloudFront's IP addresses change and differ between edge locations.
  - text: An MX record for example.com that points to the distribution
    why: MX records direct email, not web traffic.
explanation: >-
  Alias records work at the apex, return the distribution's current IP addresses, and queries to
  them are free.
```

## Routing policies

Every record has a routing policy. Records with the same name and type but different routing
settings each need a unique **set identifier**.

| Policy | Answers with | Typical use |
|---|---|---|
| **Simple** | All values of one record, in random order | A single resource |
| **Weighted** | Records in proportion to their weights (0 to 255) | Canary releases, A/B tests, moving traffic gradually |
| **Latency** | The record in the Region with the lowest latency for the user | Multi-Region applications that want the fastest Region |
| **Failover** | The primary while it is healthy, otherwise the secondary | Active-passive disaster recovery |
| **Geolocation** | The record for the user's continent, country or US state, with a default record for everyone else | Localized content, legal restrictions, distribution rights |
| **Geoproximity** | The nearest resource, adjusted by a **bias** that grows or shrinks each region | Moving traffic between locations by distance |
| **IP-based** | The record for the CIDR block the query comes from | Routing known networks, such as an ISP's customers, to a chosen endpoint |
| **Multivalue answer** | Up to eight healthy records, chosen at random | Simple client-side spreading with health checks |

You can nest policies: for example, latency records for two Regions, each an alias to weighted
records for two load balancers in that Region.

:::exam
*"Send users to the Region that gives them the best performance"* → **latency**. *"Users in
Germany must be served from the EU because of the law"* → **geolocation** (latency doesn't
guarantee where users land). *"Send 10% of traffic to the new version"* → **weighted**. *"Use the
standby Region only when the primary fails"* → **failover**. Multivalue answer is not a load
balancer: when you need one, use **ELB**.
:::

```card
id: c-r53-geolocation-vs-latency
front: Geolocation, geoproximity or latency routing?
back: Geolocation — by where the user is (continent, country, US state); needs a default record; use it for compliance and localization. Geoproximity — by distance to your resources, with a bias to shift traffic. Latency — by measured network latency to AWS Regions; the fastest Region, wherever it is.
```

## Health checks and failover

A **health check** sends requests to an endpoint from checkers around the world and marks it
unhealthy when enough of them fail. A record with a health check is answered only while the check
is healthy.

- **Endpoint checks** test an IP address or domain name over HTTP, HTTPS or TCP, optionally
  looking for a string in the response. The interval is 30 seconds (or 10 seconds at a higher
  price), and the failure threshold says how many failures in a row mark it unhealthy.
- **Calculated checks** combine other checks: healthy when at least *n* of them are.
- **CloudWatch alarm checks** follow an alarm. Route 53's checkers are on the internet and can't
  reach a private IP address, so use an alarm on a metric to check **private resources**.
- On an **alias** record, **Evaluate target health** uses the health of the target itself, such
  as a load balancer with no healthy targets, without a separate health check.

```mermaid
flowchart LR
  u((Users)) --> r53{Route 53<br/>app.example.com}
  r53 -->|PRIMARY, healthy| a[ALB in eu-west-1]
  r53 -.->|SECONDARY, when the<br/>primary is unhealthy| b[ALB in eu-central-1]
  hc[Health check] --> a
```

**Active-passive** uses failover records: all users go to the primary until its health check
fails. **Active-active** uses latency, weighted or geolocation records with health checks: all
Regions serve users, and an unhealthy one simply stops being returned.

DNS failover is only as fast as caching allows. Resolvers keep an answer for its **TTL**, so a
record with a one-hour TTL can keep users on a failed endpoint for an hour. Use TTLs of a minute
or less for records that fail over, accepting more queries in exchange.

### Fail over through the data plane

Answering queries and running health checks (the **data plane**) keep working even when parts of
AWS are impaired. Creating and changing records (the **control plane**) depends on a single
Region, so a recovery plan should not depend on editing records during an outage. Prefer health
checks that switch traffic on their own, or **Amazon Application Recovery Controller (ARC)**:

- **Routing controls** are on/off switches, attached to health checks, that you flip through a
  highly available cluster of endpoints in five Regions to move traffic between Regions.
- **Region switch** (since August 2025) runs a recovery plan that moves a multi-Region
  application out of a Region, step by step. Plans are replicated to every Region the
  application uses, so recovery doesn't depend on the Region you are leaving.
- **Zonal shift** moves traffic for a load balancer, an EC2 Auto Scaling group or an EKS cluster
  away from an impaired Availability Zone for a set time; **zonal autoshift** lets AWS do this
  for you when it detects a problem in an AZ.

Since November 2025, you can also turn on **accelerated recovery** for a public hosted zone. It
targets regaining the ability to change the zone's records within 60 minutes if AWS services in
US East (N. Virginia) become unavailable, at no extra charge.

```question
id: r53-private-health
domain: resilient
prompt: >-
  A failover record points at an internal Network Load Balancer that has only private IP
  addresses. The team wants Route 53 to fail over to a second Region when the application behind
  it stops processing requests. How should they monitor the primary?
choices:
  - text: Create a CloudWatch alarm on an application metric and a Route 53 health check that follows the alarm
    correct: true
  - text: Create an HTTPS endpoint health check for the load balancer's private IP addresses
    why: Route 53 health checkers run on the internet and can't reach private IP addresses.
  - text: Set a TTL of 0 on the primary record
    why: TTLs don't detect failures, and very short TTLs only increase queries.
  - text: Use multivalue answer routing instead of failover routing
    why: Multivalue answer also needs health checks to remove failed answers.
explanation: >-
  CloudWatch alarm health checks let Route 53 act on the health of resources that its checkers
  can't reach from the internet.
```

## More Route 53 features

- **Domain registration** and transfers, with automatic renewal.
- **DNSSEC signing** for public zones, to protect answers from spoofing. The signing key is a KMS
  key in us-east-1.
- **Query logging** for public zones, and **Resolver query logging** for queries from your VPCs.
- **Traffic flow** builds complex routing trees visually and versions them as traffic policies.
- **Route 53 Resolver** answers DNS in every VPC. Inbound and outbound endpoints connect it to
  on-premises DNS (see *Connecting networks*), and **DNS Firewall** filters the domains that
  workloads may resolve (see *Amazon VPC*). **Route 53 Profiles** share one DNS setup — private
  hosted zone associations, Resolver rules and DNS Firewall rule groups — with many VPCs and
  accounts.

```reflect
prompt: Your company runs the same application in us-east-1 and eu-west-1 and wants users in Europe to stay in Europe for data protection reasons, while everyone else gets the fastest Region. If a Region fails, users should move to the other one. Which records would you create?
answer: >-
  Geolocation records: one for Europe pointing to eu-west-1, and a default record for everyone
  else. The default could be an alias to a set of latency records for both Regions, so non-European
  users get the fastest one. Health checks on each Region's endpoint (or evaluate target health on
  alias records to the load balancers) remove a failed Region. Note the trade-off: if eu-west-1
  fails, sending European users to us-east-1 may break the data protection requirement, so the
  business must decide whether the European record has a fallback at all — or whether a second EU
  Region should be the standby.
```
