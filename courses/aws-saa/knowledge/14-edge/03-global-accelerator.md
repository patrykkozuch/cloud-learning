---
title: Global Accelerator and protection at the edge
minutes: 25
objectives:
  - Explain how Global Accelerator routes TCP and UDP traffic over the AWS global network to healthy endpoints
  - Choose between CloudFront, Global Accelerator, Route 53 and S3 Transfer Acceleration for a global application
  - Protect internet-facing applications with AWS WAF rules and AWS Shield
key_points:
  - Global Accelerator gives an application two static anycast IPv4 addresses (four with dual-stack); users enter the AWS network at the nearest edge location
  - Unhealthy endpoints stop receiving new connections at once, without waiting for DNS caches to expire
  - Traffic dials set how much of a Region's traffic its endpoint group accepts; weights split traffic between endpoints
  - CloudFront caches HTTP content; Global Accelerator speeds up any TCP or UDP application and gives it fixed IP addresses
  - AWS WAF filters HTTP requests with rules, rate limits and managed rule groups on CloudFront, ALB, API Gateway, AppSync and more
  - Shield Standard protects every customer for free; Shield Advanced adds DDoS response experts, cost protection and automatic application-layer mitigation
pretest: [ga-static-ips, shield-advanced-cost]
---

## AWS Global Accelerator

Global Accelerator puts a fixed front door in front of your application:

- Each **standard accelerator** gets **two static IPv4 addresses**, from two independent
  network zones (a **dual-stack** accelerator adds two IPv6 addresses). They are **anycast**:
  the same addresses are announced from every edge location, so each user connects to the
  nearest one. You can also bring your own IP ranges (BYOIP).
- Traffic then crosses the **AWS global network** instead of the public internet, to the nearest
  healthy **endpoint group** — one per Region.
- Endpoints are Application Load Balancers, Network Load Balancers, EC2 instances and Elastic IP
  addresses. Global Accelerator can pass the client's IP address on to ALB and EC2 endpoints.

```mermaid
flowchart LR
  u1((Users in Europe)) --> e1[Edge location]
  u2((Users in Asia)) --> e2[Edge location]
  e1 & e2 -->|AWS global network| ga{Accelerator<br/>2 static anycast IPs}
  ga -->|traffic dial 100%| g1[Endpoint group eu-west-1<br/>ALB]
  ga -->|traffic dial 100%| g2[Endpoint group ap-southeast-1<br/>ALB]
```

Global Accelerator checks the health of every endpoint and sends **new connections** to another
healthy endpoint as soon as one fails — clients keep using the same IP addresses, so there are
no DNS caches to wait for. Existing connections stay until they go idle.

- **Traffic dials** (0 to 100%) set how much of the traffic headed to a Region its endpoint
  group accepts; the rest goes to other Regions. Turn a dial down to drain a Region for
  maintenance or a blue/green switch.
- **Endpoint weights** (0 to 255) split a group's traffic between endpoints.
- **Client affinity** sends all connections from one source IP address to the same endpoint,
  for stateful applications.
- **Custom routing accelerators** map ports of the accelerator to specific EC2 instances and
  ports — for example, to put the players of one game session on the same server.

You pay an hourly fee per accelerator and a data transfer premium per GB.

```question
id: ga-gaming-udp
prompt: >-
  A multiplayer game runs game servers behind Network Load Balancers in three Regions and uses
  UDP. Players connect from all over the world and complain about lag and jitter. Some corporate
  networks only allow players to reach a fixed list of IP addresses. What should a solutions
  architect recommend?
choices:
  - text: AWS Global Accelerator with an endpoint group for each Region's Network Load Balancer
    correct: true
  - text: A CloudFront distribution in front of the Network Load Balancers
    why: CloudFront serves HTTP and WebSocket traffic, not UDP game traffic.
  - text: Route 53 latency-based routing to the three Network Load Balancers
    why: Helps choose a Region, but traffic still crosses the public internet and the IP addresses aren't one fixed list.
  - text: S3 Transfer Acceleration for the game traffic
    why: Transfer Acceleration only speeds up uploads to and downloads from S3.
explanation: >-
  Global Accelerator carries TCP and UDP over the AWS network from the nearest edge location and
  gives the application two static IP addresses to allow.
```

## Choosing an edge service

| Need | Service |
|---|---|
| Cache static and dynamic HTTP content close to users; protect origins | **CloudFront** |
| Non-HTTP traffic (UDP, MQTT, VoIP, gaming) over the AWS network | **Global Accelerator** |
| Fixed IP addresses for allowlists, in front of several Regions | **Global Accelerator** (one Region only: NLB with Elastic IPs) |
| Regional failover in seconds, not limited by DNS caching | **Global Accelerator** |
| DNS-based routing by latency, location, weight or health | **Route 53** |
| Faster uploads of large objects to an S3 bucket from far away | **S3 Transfer Acceleration** |
| A Site-to-Site VPN from a distant office | **Accelerated VPN** (on Transit Gateway) |

:::exam
CloudFront and Global Accelerator both use the AWS edge network. The deciding words are
*caching* and *HTTP* (CloudFront) versus *UDP*, *TCP*, *static IP addresses* and *deterministic,
fast regional failover* (Global Accelerator).
:::

```card
id: c-ga-vs-route53
front: Global Accelerator or Route 53 for multi-Region failover?
back: Route 53 failover changes DNS answers, so clients follow only after their cached answer expires (the TTL), and some resolvers keep answers longer. Global Accelerator keeps the same static IP addresses and moves new connections to a healthy Region within seconds. Route 53 is cheaper; Global Accelerator is faster and also improves performance over the AWS network.
```

## AWS WAF

AWS WAF is a web application firewall. A **web ACL** holds **rules** evaluated in priority order,
each with an action — **allow**, **block**, **count**, **CAPTCHA** or **challenge** — and a
**default action** for requests no rule matches. Attach a web ACL to CloudFront distributions,
Application Load Balancers, API Gateway REST APIs, AppSync GraphQL APIs, Cognito user pools,
Verified Access instances or Amplify apps. It can't be attached to a Network
Load Balancer, which works below HTTP.

Rules can match:

- IP addresses (**IP sets**), countries (**geo match**), headers, query strings, the body and
  **regular expressions**;
- **SQL injection** and **cross-site scripting** patterns;
- request rates: a **rate-based rule** blocks a client (by IP address or another key) that sends
  more than a limit in a time window;
- **managed rule groups** from AWS — common exploits, known bad inputs, IP reputation, anonymous
  IPs, and paid groups for **Bot Control** and account takeover or fake account fraud — or from
  AWS Marketplace sellers.

Start new rules in **count** mode to see what they would block before you enforce them. **AWS
Firewall Manager** applies web ACLs (and Shield Advanced, security group and Network Firewall
policies) across all accounts of an organization, including new ones.

```question
id: waf-login-brute-force
domain: secure
prompt: >-
  An application behind an Application Load Balancer is targeted by a botnet that sends
  thousands of login attempts per minute from changing IP addresses. Each address sends a few
  hundred requests before it rotates. What is the MOST effective protection with the least
  effort?
choices:
  - text: An AWS WAF web ACL on the load balancer with a rate-based rule on the login path and the AWS IP reputation managed rule group
    correct: true
  - text: Network ACL rules that deny each attacking IP address
    why: The addresses keep changing, and network ACLs hold only a few rules.
  - text: Security group rules that deny the attacking addresses
    why: Security groups can't deny; they only allow.
  - text: AWS Shield Standard
    why: Already on for every customer, but it protects against network-layer floods, not application-layer login abuse.
explanation: >-
  Rate-based rules block each client that exceeds the limit, and managed IP reputation lists block
  known malicious sources before they reach the application.
```

## AWS Shield

**Shield Standard** is on for every AWS customer at no cost. It protects against the most common
network and transport layer (layer 3 and 4) DDoS attacks, such as SYN floods and UDP reflection,
especially for CloudFront, Route 53 and Global Accelerator.

**Shield Advanced** costs $3,000 a month per organization (billed to the payer account) with a
one-year commitment, plus data transfer fees. It protects CloudFront, Route 53, Global
Accelerator, load balancers and Elastic IP addresses with:

- the **Shield Response Team** (SRT), available around the clock during an attack;
- **automatic application-layer (layer 7) mitigation**, which creates AWS WAF rules for you;
- **cost protection**: credits for scaling charges caused by a DDoS attack;
- detection based on the health of your application, and detailed attack reports;
- AWS WAF fees for protected resources included, within a high monthly limit.

:::exam
*"SQL injection / cross-site scripting / block requests from a country / rate limit"* → **AWS
WAF**. *"Protect against DDoS, get 24/7 help from AWS DDoS experts and be refunded for the scaling
costs of an attack"* → **Shield Advanced**. *"Apply the same WAF rules in every account,
including new ones"* → **Firewall Manager**. Best practice for DDoS resilience: put CloudFront,
Route 53 and Global Accelerator at the edge, and keep origins private.
:::

```reflect
prompt: A public API runs on an Application Load Balancer in one Region. Partners must allow its IP addresses in their firewalls, and the company wants protection against SQL injection and DDoS attacks. Which edge services would you combine, and what does a request pass through?
answer: >-
  The fixed IP addresses point to Global Accelerator: two static anycast addresses in front of the
  ALB, which partners allow once — and the ALB can later move or be joined by another Region
  without changing them. Global Accelerator has no web ACL of its own, so attach AWS WAF to the
  ALB with the SQL injection and common-exploit managed rules. Shield Standard already protects
  the accelerator and the ALB; Shield Advanced adds the response team, layer 7 mitigation and cost
  protection if the API is critical. A request goes: partner → nearest edge location (Shield) →
  AWS global network → ALB, where AWS WAF inspects it → targets. The trade-off is caching: if the
  API's responses could be cached and partners didn't need fixed IP addresses, CloudFront with a
  web ACL would be the better front door.
```
