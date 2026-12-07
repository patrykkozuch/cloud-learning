---
title: Designing for failure
minutes: 30
objectives:
  - Estimate the availability of a design and find its single points of failure
  - Keep serving through an Availability Zone failure with static stability
  - Make calls between components resilient with timeouts, backoff with jitter, idempotency and fallbacks
  - Test resilience with AWS Fault Injection Service and track it with AWS Resilience Hub
key_points:
  - Components in series multiply their availabilities; redundant components in parallel fail only together
  - A statically stable design already has enough capacity in the remaining AZs when one fails, without scaling or control plane changes
  - Retry with exponential backoff and jitter, make operations idempotent, set timeouts, and degrade gracefully when a dependency fails
  - Load balancer health checks should test the instance itself; dependencies are monitored separately
  - Fault Injection Service runs controlled experiments such as an AZ power interruption; Resilience Hub assesses applications against their RTO and RPO
pretest: [static-stability-azs, retry-backoff-jitter]
---

## Availability arithmetic

Availability is the share of time a workload works. Each "nine" cuts the allowed downtime by ten:

| Availability | Downtime per year | Per month |
|---|---|---|
| 99% | 3.65 days | 7.2 hours |
| 99.9% | 8.8 hours | 43 minutes |
| 99.99% | 53 minutes | 4.3 minutes |
| 99.999% | 5 minutes | 26 seconds |

When a request needs **several components in series**, their availabilities multiply: a web tier
at 99.9%, an application tier at 99.9% and a database at 99.9% give about **99.7%**. When
**redundant components** work **in parallel**, the workload fails only if all of them fail: two
independent instances of 99% each give 1 − 0.01 × 0.01 = **99.99%**. So: remove single points
of failure, and add redundancy to every tier on the request path.

AWS is responsible for the resilience **of** the cloud (Regions, AZs, the services). You are
responsible for resilience **in** the cloud: spreading workloads across AZs, backups, quotas,
and how your components handle failure.

## Failure domains and static stability

Plan for failures at every level: an instance, an **Availability Zone**, a **Region**, and a
dependency such as another service or a third-party API. Production workloads run in **at least
two AZs** — usually three — with load balancers, Auto Scaling groups, Multi-AZ databases and
NAT gateways in each AZ. Multi-Region designs are for disaster recovery, latency or regulation,
and cost more.

A **statically stable** design keeps working through a failure without having to change
anything: no scaling, no new resources, no control plane calls at the worst moment. If the
application needs six instances at peak, run them so that losing any one AZ still leaves six:

```mermaid
flowchart LR
  subgraph a[AZ a]
    a1[3 instances]
  end
  subgraph b[AZ b]
    b1[3 instances]
  end
  subgraph c[AZ c, failed]
    c1[3 instances]
  end
  alb[Load balancer] --> a1 & b1
  alb -. no traffic .-> c1
```

Three instances in each of three AZs (nine in total) leave six when an AZ fails. Two per AZ
would leave four and depend on Auto Scaling launching more while the AZ is impaired — when
capacity may be scarce. Over-provisioning by a third is the price of static stability; with
only two AZs, you need double.

**ARC zonal shift** and **zonal autoshift** (see the edge networking module) move load balancer
and Auto Scaling traffic away from an impaired AZ — which only helps if the other AZs can carry
the load.

## Calls between components

Most outages spread through dependencies. A few patterns stop that:

- **Timeouts** on every network call, so a slow dependency doesn't tie up all threads.
- **Retries with exponential backoff and jitter**: wait 100 ms, 200 ms, 400 ms… each with a
  random part, and cap the number of attempts. Without backoff, clients retry together and keep
  an overloaded service down (a retry storm). AWS SDKs do this by default.
- **Idempotency**: a retried request must not charge a card twice. Clients send a unique request
  ID; the service records it (for example, with a DynamoDB conditional write) and returns the
  first result for repeats. Queues and event sources deliver **at least once**, so consumers must
  handle duplicates too.
- **Circuit breakers and graceful degradation**: after repeated failures, stop calling the
  dependency for a while and serve a fallback — cached recommendations, a static page, "delivery
  estimate unavailable" — instead of failing the whole page.
- **Load shedding and throttling**: reject excess requests early (API Gateway throttling, queue
  length limits) so the requests you accept succeed.
- **Loose coupling**: a queue between tiers absorbs spikes and lets the consumer recover at its
  own pace.

**Health checks** decide which targets receive traffic. A load balancer's health check should
test the target itself (the process answers, its local disk works). If it also tests a shared
database, one database blip marks every target unhealthy at once. Watch dependencies with
CloudWatch alarms instead. (When all targets fail their checks, an ALB **fails open** and sends
traffic to all of them anyway.)

To limit the **blast radius** of a bad deployment or a poison request, large services split
customers into independent **cells**, each a full copy of the stack, or assign each customer to
a random subset of instances (**shuffle sharding**), so a failure reaches only a fraction of
customers.

```question
id: graceful-degradation
prompt: >-
  A product page calls an internal recommendation service. When that service slows down, page
  requests pile up, the web tier runs out of threads, and the whole site fails. The business would
  rather show the page without personalized recommendations. What should a solutions architect
  recommend?
choices:
  - text: Call the recommendation service with a short timeout and a circuit breaker, and show cached bestsellers when it fails
    correct: true
  - text: Retry each failed call to the recommendation service immediately, up to ten times
    why: Immediate retries add load to a service that is already slow, and pages wait even longer.
  - text: Scale the web tier to twice as many instances
    why: More instances also run out of threads while every request waits on the slow service.
  - text: Move the recommendation service into the same Auto Scaling group as the web tier
    why: The dependency would still be slow, and failures would now share the same instances.
explanation: >-
  Timeouts free the threads, the circuit breaker stops calling a failing service, and the
  fallback keeps the page useful: graceful degradation.
```

## Testing resilience

Resilience you haven't tested is a hope. **AWS Fault Injection Service (FIS)** runs controlled
**experiments**: stop or terminate instances, throttle or fail API calls, add network latency,
pause I/O, fail over databases, or run a ready-made **scenario** such as **AZ Availability:
Power Interruption**, which disrupts several services in one AZ at once. **Stop conditions**
(CloudWatch alarms) end an experiment automatically if it hurts more than planned. Run them in
test environments first, then as regular **game days**.

**AWS Resilience Hub** assesses an application — defined from CloudFormation stacks, Terraform
state files, resource groups or EKS clusters — against a **resiliency policy** with RTO and RPO targets for
AZ, Region, infrastructure and application failures. It reports where the targets can't be met,
recommends changes, alarms and FIS experiments, and can reassess after every deployment to catch
drift.

```card
id: c-availability-math
front: How do you combine availabilities?
back: In series (all needed), multiply — three tiers at 99.9% give about 99.7%. In parallel (any one is enough), multiply the failure rates — two 99% instances give 1 − 0.01² = 99.99%. Redundancy in every tier raises availability.
```

```card
id: c-static-stability
front: What is static stability?
back: The workload survives a failure without changing anything — no scaling, no control plane calls. For an AZ failure, run enough capacity in each AZ that the others carry the full load (3 AZs × 50% of peak, or 2 AZs × 100%).
```

```reflect
prompt: >-
  A checkout API runs on EC2 instances in one AZ behind an ALB, calls a payment provider's API,
  and writes to an RDS Single-AZ database. List the single points of failure, and what you would
  change for each.
answer: >-
  The AZ: spread the instances across three AZs in an Auto Scaling group with enough capacity to
  lose one AZ. The database: RDS Multi-AZ (or Aurora with replicas in other AZs) for automatic
  failover. The payment call: a timeout, retries with backoff and jitter, and an idempotency key
  so a retried payment isn't charged twice; queue orders for later processing if the provider is
  down for long. Also check the NAT gateways (one per AZ) and the health check (test the instance,
  not the payment provider). Then prove it with a Fault Injection Service AZ experiment.
```
