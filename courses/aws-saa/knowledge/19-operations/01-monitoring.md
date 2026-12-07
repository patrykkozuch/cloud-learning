---
title: Monitoring with CloudWatch and X-Ray
minutes: 35
objectives:
  - Collect the metrics a workload needs, including memory and disk space from inside instances
  - Design alarms that act on real problems and page only when it matters
  - Keep, search, stream and turn logs into metrics with CloudWatch Logs
  - Trace requests across services and test the user experience from outside
key_points:
  - EC2 publishes metrics every 5 minutes, or every minute with detailed monitoring; memory and disk space need the CloudWatch agent inside the instance
  - An alarm watches one metric or a metric math expression; M out of N data points and the missing data setting control noise, and composite alarms combine alarms
  - Alarm actions notify through SNS, recover, reboot, stop or terminate an instance, scale an Auto Scaling group or invoke Lambda
  - CloudWatch Logs keeps logs for the retention you set; metric filters turn lines into metrics, subscription filters stream them to Lambda, Kinesis or Firehose, and Logs Insights queries them
  - X-Ray traces requests across services, Synthetics canaries test endpoints from outside, and RUM measures what real users experience
pretest: [cw-memory-metric, cw-composite-noise]
labs: [observability]
---

## CloudWatch metrics

A **metric** is a time series of data points in a **namespace** (such as `AWS/EC2`), identified by
its name and **dimensions** (such as `InstanceId`). An alarm or a graph reads it over a **period**
with a **statistic**: `Sum`, `Average`, `Minimum`, `Maximum`, `SampleCount` or a **percentile**
such as `p99`, the value 99% of data points stay under. Averages hide the slowest requests, so
latency alarms usually use p90 or p99.

Most services publish metrics for free. **EC2 basic monitoring** sends data every **5 minutes**;
**detailed monitoring** (paid) sends it every **minute**, so alarms and scaling react faster.
CloudWatch keeps 1-minute data for 15 days, 5-minute data for 63 days and hourly data for 15
months.

EC2 metrics come from the hypervisor, which can't see inside the operating system: CPU, network
and disk I/O are there, but **memory use, disk space and processes are not**. The **CloudWatch
agent** collects those — and log files — from inside EC2 instances and on-premises servers; keep
its configuration in Parameter Store and install it with Systems Manager. Your own code can send
**custom metrics** with `PutMetricData`, at standard (1-minute) or **high resolution** (down to
1 second), or write them as structured log lines in the **embedded metric format**, which is
convenient in Lambda. **Metric streams** send metrics continuously through Firehose to S3 or to
another monitoring tool.

```question
id: cw-high-resolution-scaling
domain: performant
prompt: >-
  An Auto Scaling group scales on CPU utilization, but traffic spikes overload the instances for
  several minutes before new ones are added. The scaling policy is a target tracking policy based
  on the group's average CPU, and the instances use basic monitoring. What should a solutions
  architect change FIRST?
choices:
  - text: Turn on detailed monitoring for the instances so the metrics arrive every minute
    correct: true
  - text: Move the instances to a larger instance type
    why: Bigger instances raise capacity but don't make scaling react sooner.
  - text: Add a CloudWatch Logs metric filter for CPU utilization
    why: CPU utilization isn't in the logs, and a filter wouldn't make data arrive faster.
  - text: Change the policy to a scheduled action every 5 minutes
    why: Schedules don't follow unpredictable spikes.
explanation: >-
  With basic monitoring, a spike shows up in 5-minute data points, which delays scaling. One-minute
  data lets the policy react up to five times sooner; predictive scaling or warm pools help further.
```

## Alarms

An **alarm** watches a metric — or a **metric math** expression such as errors ÷ requests × 100 —
and is in one of three states: **OK**, **ALARM** or **INSUFFICIENT_DATA**. Three settings decide
when it changes state:

- **Period and threshold**: for example, the 1-minute `Sum` of errors ≥ 5.
- **M out of N data points**: `datapoints_to_alarm` of the last `evaluation_periods` must breach.
  3 of 3 waits for a sustained problem; 2 of 3 tolerates a single good minute in the middle.
- **Missing data**: treated as `missing` (the default), `notBreaching`, `breaching` or `ignore`.
  A queue with no messages sends no data — that's fine (`notBreaching`); a heartbeat that stops
  arriving is a problem (`breaching`).

When the state changes, an alarm can **notify an SNS topic** (email, SMS, chat, a paging tool),
**recover, reboot, stop or terminate** an EC2 instance, **scale** an Auto Scaling group, **invoke
a Lambda function** or create a Systems Manager **OpsItem**. The **recover** action, on the
`StatusCheckFailed_System` metric, moves an instance to healthy hardware and keeps its instance
ID, private and Elastic IP addresses and EBS volumes; most current instance types also recover
automatically by default.

**Anomaly detection** learns a metric's normal pattern — daily and weekly cycles included — and
alarms when it leaves the expected band, which suits metrics without a fixed threshold.
**Composite alarms** combine other alarms with `AND`, `OR` and `NOT`: page only when errors *and*
latency are high, or keep quiet during a deployment with an **action suppressor**. The child
alarms keep no actions and simply show on dashboards.

```question
id: cw-error-rate
prompt: >-
  An API's traffic varies from 50 to 50,000 requests a minute. An alarm on the number of 5XX errors
  either fires constantly at peak or misses problems at night. The team wants to alarm when more
  than 2% of requests fail. What is the MOST operationally efficient solution?
choices:
  - text: An alarm on a metric math expression that divides 5XX errors by the request count
    correct: true
  - text: Two alarms with different thresholds, turned on and off by a schedule
    why: Fragile and still wrong between the scheduled times.
  - text: A Lambda function that computes the rate every minute and publishes a custom metric
    why: Works, but adds code to run and maintain for what metric math does natively.
  - text: An anomaly detection alarm on the request count
    why: Watches traffic, not the share of failures.
explanation: >-
  Metric math computes the error rate from the two metrics, and the alarm compares it with 2%
  regardless of traffic.
```

## CloudWatch Logs

Logs go to **log groups** (one per application or component), made of **log streams** (one per
instance, container or function). Lambda, API Gateway, ECS (`awslogs` driver or FireLens), VPC
Flow Logs, Route 53 query logs and CloudTrail all write there; the CloudWatch agent sends files
from servers. Each log group has a **retention** period — from a day to ten years, or never
expire, the default — and can be encrypted with a KMS key. The **Infrequent Access** log class
halves the ingestion price but supports fewer features: use it for logs you rarely look at.

What you can do with them:

- **Metric filters** turn matching lines into metrics — count `ERROR` lines, or extract a
  `latency_ms` field — which you then alarm on.
- **Subscription filters** stream matching lines in near real time to **Lambda**, **Kinesis Data
  Streams**, **Amazon Data Firehose** (on to S3, OpenSearch or a partner) or OpenSearch Service,
  also into another account: the usual way to **centralize logs** from many accounts.
- **Logs Insights** queries one or many log groups with a purpose-built query language (it can
  also write the query from a question in plain language); **Live Tail** follows logs as they
  arrive.
- **Export to S3** copies a time range in a batch task — for occasional archives, not continuous
  delivery (use Firehose for that).
- **Data protection policies** find and mask sensitive data such as email addresses in log
  events.

```card
id: c-cw-agent
front: Which EC2 metrics need the CloudWatch agent?
back: Anything only visible inside the operating system — memory use, disk space, swap, processes — and log files. CPU, network, disk I/O and status checks come from the hypervisor without an agent, every 5 minutes (every minute with detailed monitoring).
```

## Dashboards and observability across accounts

**Dashboards** show metrics, logs queries and alarm states from any Region — and from other
accounts — on one page; they can be shared outside the console. **Cross-account observability**
links source accounts to a central **monitoring account**, which can then search and alarm on
their metrics, logs and traces without copying anything. Curated views add more depth:
**Container Insights** (ECS, EKS), **Lambda Insights**, **Database Insights**, and **Application
Signals**, which shows the health of services and their dependencies against service level
objectives.

For containers and open-source tooling, **Amazon Managed Service for Prometheus** stores and
queries Prometheus metrics at scale, and **Amazon Managed Grafana** builds dashboards over many
data sources — CloudWatch, Prometheus, X-Ray, OpenSearch and others — with single sign-on.

## Tracing and the user experience

In a request that crosses API Gateway, Lambda, a queue and three microservices, metrics tell you
*that* it's slow, not *where*. **AWS X-Ray** collects **traces**: each request gets an ID, and
every component records a **segment** with timings and errors, which X-Ray assembles into a
**trace map** of services and their latencies. Instrument applications with **OpenTelemetry**
(the AWS Distro for OpenTelemetry); the X-Ray SDKs and daemon have been in maintenance mode since
February 2026. Lambda and API Gateway can send traces with a setting.

**CloudWatch Synthetics** runs **canaries** — scripts that load a page, call an API or click
through a sign-in flow — every few minutes from outside, so you learn that checkout is broken at
3 a.m. before customers do. **CloudWatch RUM** (real user monitoring) collects page load times,
errors and sessions from real users' browsers.

| Question | Use |
|---|---|
| Is CPU high? Tell me and add instances | CloudWatch **metric + alarm** (+ scaling) |
| How much memory and disk is used inside the instances? | CloudWatch **agent** |
| How many errors are in the application logs? | **Metric filter** + alarm |
| Find all requests from one customer in the last hour | **Logs Insights** |
| Stream every log line to a central account or S3 | **Subscription filter** → Firehose |
| Which service in the call chain adds the latency? | **X-Ray** traces |
| Does the sign-in page work, every 5 minutes, from outside? | **Synthetics** canary |
| What do real users experience in the browser? | **RUM** |

:::exam
"Memory" or "disk space" in EC2 means the **CloudWatch agent**. "Fewer, more meaningful alerts"
means **composite alarms**. "Near real time to S3, OpenSearch or another account" means a
**subscription filter** with Firehose or Kinesis. "Which microservice is slow" means **X-Ray**.
:::

```card
id: c-alarm-tuning
front: How do you make a CloudWatch alarm less noisy?
back: Fire on M out of N data points instead of one, choose how missing data counts (notBreaching for metrics that only report activity), alarm on rates or percentiles with metric math, use anomaly detection for metrics without a fixed threshold, and page only through a composite alarm that combines the signals.
```

```reflect
prompt: >-
  An online shop runs on EC2 instances behind an ALB, with a queue of orders processed by Lambda.
  Which three alarms would you create first, which statistic and missing-data setting would each
  use, and which of them should wake someone up?
answer: >-
  For example: the ALB's 5XX error rate (metric math on HTTPCode_Target_5XX_Count ÷ RequestCount,
  1-minute periods, 3 of 5, notBreaching); p99 TargetResponseTime above the target (3 of 3); and
  the queue's ApproximateAgeOfOldestMessage above a few minutes (Maximum, notBreaching), which
  shows that order processing is falling behind. Page through a composite alarm when customers
  are affected — errors or latency, or orders stuck — and send the rest to a dashboard or a chat
  channel. Add a Synthetics canary for the checkout flow.
```
