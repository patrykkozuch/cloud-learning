---
title: Elastic Load Balancing
minutes: 25
objectives:
  - Choose between Application, Network and Gateway Load Balancers
  - Route requests by host, path and headers, and terminate TLS with ACM certificates
  - Configure health checks, deregistration delay, stickiness and cross-zone load balancing
key_points:
  - Application Load Balancers work at layer 7 — HTTP(S), path, host and header routing, redirects, authentication, Lambda targets, WAF
  - Network Load Balancers work at layer 4 — TCP, UDP and TLS, very high throughput, a static IP per AZ, client IP preserved
  - Gateway Load Balancers insert third-party appliances transparently into the traffic path
  - Load balancers send traffic only to targets that pass health checks, and span the AZs you enable
  - Deregistration delay lets in-flight requests finish before a target is removed
  - TLS certificates from AWS Certificate Manager are renewed automatically when used on load balancers
pretest: [elb-path-routing, elb-static-ip]
labs: [web-tier-ha]
---

A load balancer gives clients one stable endpoint and spreads their requests over healthy
targets in several AZs. Combined with Auto Scaling, it is the standard way to make a fleet both
**highly available** and **elastic**. Elastic Load Balancing (ELB) is managed, scales on its own
and is redundant across the AZs you enable.

## Three load balancers

| | Application Load Balancer (ALB) | Network Load Balancer (NLB) | Gateway Load Balancer (GWLB) |
|---|---|---|---|
| Layer | 7: HTTP, HTTPS, HTTP/2, gRPC, WebSockets | 4: TCP, UDP, TLS | 3: IP packets (GENEVE) |
| Routing | Rules on host, path, headers, method, query string, source IP | Port and protocol | All traffic to appliance fleet |
| Addresses | DNS name; IP addresses change | DNS name and **one static IP per AZ** (or your Elastic IPs) | — |
| Targets | Instances, IP addresses, **Lambda functions** | Instances, IP addresses, **an ALB** | Appliance instances or IPs |
| Client IP | In the `X-Forwarded-For` header | **Preserved** in the packets | Preserved |
| Extras | Redirects, fixed responses, authentication (Cognito, OIDC), AWS WAF, weighted target groups | Extreme throughput, very low latency, PrivateLink endpoint services | Firewalls, IDS/IPS appliances |

:::exam
Keywords map almost directly: **path or host-based routing, HTTP headers, microservices,
Lambda, WAF, user authentication** → ALB. **Static IP addresses, allowlisting, UDP, millions of
requests per second, ultra-low latency, non-HTTP protocols, PrivateLink** → NLB. **Third-party
virtual appliances** → GWLB. Need static IPs **and** path routing? Put an ALB behind an NLB (ALB
as an NLB target) or use AWS Global Accelerator in front of the ALB.
:::

## Listeners, rules and target groups

A **listener** waits on a port and protocol; its **rules** decide which **target group** gets a
request:

```mermaid
flowchart LR
  client((Clients)) -->|HTTPS :443| listener[Listener :443<br/>ACM certificate]
  listener -->|"host api.example.com"| api[Target group: API<br/>ECS tasks]
  listener -->|"path /images/*"| img[Target group: images<br/>Lambda]
  listener -->|default| web[Target group: web<br/>EC2 instances]
  http((HTTP :80)) -->|redirect to HTTPS| listener
```

- **TLS termination**: the ALB or NLB holds the certificate, from **AWS Certificate Manager
  (ACM)**, which provides public certificates for free and renews them automatically. With
  **SNI**, one HTTPS listener serves several domains with different certificates.
- A **redirect** action on port 80 sends HTTP clients to HTTPS.
- **Weighted target groups** in one forward action split traffic, for blue/green or canary
  releases.

## Health checks and draining

Each target group runs **health checks** — for example `GET /health` every 15 seconds — and
sends traffic only to targets that pass. When a target is deregistered (scale-in, deployment),
**deregistration delay** (connection draining, 300 seconds by default) stops new requests to it
while in-flight requests finish. Set it a little above your longest request.

Other target group settings worth knowing:

- **Stickiness** (session affinity) sends a client to the same target, with a load balancer
  cookie or your application's cookie. Better: keep session state outside the instances (in
  ElastiCache or DynamoDB) so any target can serve any request.
- **Slow start** ramps traffic up gradually for new targets that need to warm caches.

## Cross-zone load balancing

With cross-zone load balancing, each load balancer node spreads traffic across targets in
**all** enabled AZs, not just its own. It is **on by default for ALBs** (no extra charge) and
**off by default for NLBs and GWLBs** (inter-AZ data transfer is charged when you turn it on).
Without it, an AZ with fewer targets gives each of them more load.

```card
id: c-elb-alb-vs-nlb
front: ALB vs NLB in one line each?
back: "ALB: layer 7 HTTP(S) routing by host, path and headers, Lambda targets, WAF, auth. NLB: layer 4 TCP/UDP/TLS, static IP per AZ, client IP preserved, extreme throughput and low latency."
```

```question
id: elb-gaming-udp
prompt: >-
  A multiplayer game backend runs on EC2 and communicates with clients over UDP. Players connect
  from all over the world, and partners must allowlist fixed IP addresses. Which load balancer
  should be used?
choices:
  - text: A Network Load Balancer with an Elastic IP address in each AZ
    correct: true
  - text: An Application Load Balancer
    why: ALBs handle HTTP-based traffic only, and their IP addresses change.
  - text: A Gateway Load Balancer
    why: GWLBs insert security appliances; they do not serve clients.
  - text: A Classic Load Balancer
    why: It does not support UDP and is a legacy option.
explanation: NLBs support UDP and can use Elastic IP addresses, giving static IPs per AZ.
```

```question
id: elb-session-state
prompt: >-
  Users of a shopping site behind an ALB lose their shopping carts whenever Auto Scaling removes
  an instance. Carts are stored in the instances' memory. What is the MOST resilient fix?
choices:
  - text: Store session data in Amazon ElastiCache or DynamoDB so that any instance can serve any user
    correct: true
  - text: Enable sticky sessions on the target group
    why: Users stay on one instance, but carts are still lost when that instance goes away.
  - text: Increase the deregistration delay to one hour
    why: It delays the loss and slows every scale-in and deployment.
  - text: Disable scale-in on the Auto Scaling group
    why: Instance failures would still lose carts, and costs would grow.
explanation: Stateless instances with external session storage survive scale-in, failures and deployments.
```

```reflect
prompt: A team wants to expose 12 microservices through one domain name, each under its own path, with TLS and a web application firewall. Some services run on ECS, some on Lambda. Which load balancer setup would you propose, and why?
answer: >-
  One internet-facing ALB with an HTTPS listener using an ACM certificate, a redirect from port
  80, and one listener rule per path forwarding to a target group per service — IP targets for
  ECS tasks, Lambda targets for the functions. AWS WAF attaches to the ALB. An NLB could not route
  by path or call Lambda; API Gateway would be an alternative for the Lambda-only APIs.
```
