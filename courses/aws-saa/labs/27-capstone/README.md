# Capstone: fix what the architecture review found

The orders team built its new order platform in three weeks to make a launch date. Customers
reach an order API through an Application Load Balancer; the API runs on EC2 instances in an
Auto Scaling group, stores orders in DynamoDB, keeps PDF receipts in S3 and hands slow work, such
as sending receipts by email, to an SQS queue. It works. Before more traffic moves to it, the
architecture board reviewed it against the four pillars the exam is built on, and sent the team a
list of findings.

You are on the team. The Terraform in this lab is the platform as it runs today: `network.tf`
(VPC, subnets, NAT, routes), `web.tf` (security groups, launch template, load balancer, Auto
Scaling group), `data.tf` (table, bucket, queue) and `iam.tf` (the servers' role). Fix every
finding without changing what the platform does. The comments in the files tell you how each
problem got there.

This is a challenge: there are no TODOs. Work through the findings in any order and use
**Run checks** as your acceptance tests. Every fix uses something from an earlier module.

## Findings

**Security**

1. **The servers are open to the internet.** Their security group `saa-orders-app` accepts port
   8080 and SSH (port 22) from `0.0.0.0/0`. Only the load balancer should reach them, on port
   8080. Administrators use Systems Manager Session Manager, so nobody needs SSH.
2. **The servers' role can do anything.** The inline policy `order-api` allows `*` on `*`. The
   API only reads and writes orders in `saa-orders` (`GetItem`, `PutItem`, `UpdateItem`,
   `Query`), reads and writes receipts in `saa-orders-receipts` (`GetObject`, `PutObject`), works
   through jobs in `saa-orders-jobs` (`SendMessage`, `ReceiveMessage`, `DeleteMessage`,
   `ChangeMessageVisibility`) and uses the data key (`Decrypt`, `GenerateDataKey`). Grant exactly
   that, on those resources and no others, with no wildcards in the actions.
3. **The instance metadata service accepts IMDSv1**, so a server-side request forgery bug in the
   API could read the role's credentials. Require IMDSv2.
4. **Data is encrypted only with AWS owned keys**, which the team can't audit or control.
   Create one **customer managed KMS key**, with automatic rotation, and use it for the table, the
   bucket (SSE-KMS with an **S3 Bucket Key**) and the queues. The bucket must **refuse requests
   that don't use TLS**.
5. **The receipts bucket is public.** Block Public Access was turned off so the marketing site
   could link to sample receipts under `samples/`, and the bucket policy still lets anyone read
   them. The site has its own copies now: remove the public statement and turn all four **Block
   Public Access** settings back on.

**Reliability**

6. **The web tier lives in one AZ.** The Auto Scaling group launches a single server, in one app
   subnet, and replaces it only if the instance stops. Use the app subnets in **both AZs**, keep
   at least **2 servers**, and replace servers that fail the **load balancer's health checks**.
   Both app subnets also reach the internet through **one NAT gateway** in `us-east-1a`: give
   each AZ its own.
7. **Data can't be recovered.** Turn on **point-in-time recovery** for `saa-orders` and
   **versioning** for `saa-orders-receipts`. A job that always fails is retried until it expires:
   move it to a **dead-letter queue** `saa-orders-jobs-dlq` after at most **5** receives, and keep
   it there for **14 days**.

**Performance efficiency**

8. **The web tier never grows.** At lunchtime response times climb to several seconds while the
   group stays the same size. The load test showed that a server handles about 1,500 requests a
   minute before it slows down, long before its CPU is busy. Add a **target tracking** policy that
   keeps about **1,000 requests a minute per server** (`ALBRequestCountPerTarget`).

**Cost optimization**

9. **The NAT gateway bill is the platform's biggest line item.** Almost every byte it processes
   goes to S3 and DynamoDB. Give the app subnets **gateway endpoints** for both services.
10. **Receipts are kept forever in S3 Standard.** Customers rarely open a receipt after the first
    month. In one lifecycle rule for the whole bucket: move receipts to **Standard-IA after 30
    days**, delete **noncurrent versions 30 days** after they are replaced, and abort
    **incomplete multipart uploads after 7 days**.

## The platform after the review

```mermaid
flowchart LR
  users([Customers]) -->|HTTP 80| alb[Load balancer<br/>saa-orders<br/>public subnets a and b]
  alb -->|8080, from the ALB only| asg[Auto Scaling group saa-orders-app<br/>app subnets a and b, at least 2 servers<br/>scales on requests per server]
  asg -->|gateway endpoint| table[(DynamoDB saa-orders<br/>PITR)]
  asg -->|gateway endpoint| bucket[(S3 saa-orders-receipts<br/>versioned, private, TLS only,<br/>Standard-IA after 30 days)]
  asg -->|NAT gateway in its own AZ| queue[SQS saa-orders-jobs]
  queue -->|after 5 receives| dlq[SQS saa-orders-jobs-dlq<br/>14 days]
  key{{KMS key<br/>customer managed, rotated}} -.encrypts.-> table & bucket & queue & dlq
```

Click **Init**, then **Apply** to deploy the platform as it is, and **Run checks** to see the
findings fail. Fix them one by one, applying as you go. Expect each **Apply** to take a few
minutes: the emulator creates SQS queues and S3 lifecycle rules slowly.

:::note About the emulator
The emulator stores the whole platform, but it doesn't start real servers, route traffic or
enforce policies: the checks read the configuration the way a reviewer would. It doesn't report a
scaling policy's `enabled` flag either, so once you add the policy, **Plan** keeps showing an
in-place update for `aws_autoscaling_policy`; on AWS it would show no changes. On AWS, this design
costs roughly $130 a month before any traffic, about half of it for the two NAT gateways. The
gateway endpoints are free, and the KMS key costs $1 a month.
:::

**Explore:**

- The servers still reach SQS and KMS through the NAT gateways. Which **interface endpoints**
  would remove the NAT gateways completely, and at what point do they cost less than the NAT
  gateways do?
- Session Manager needs the `ssm`, `ssmmessages` and `ec2messages` endpoints (or a NAT gateway)
  and a managed policy on the role. Which one, and does it break the least-privilege check?
- A bad deployment wrote wrong prices into 5,000 orders at 14:02. Walk through the restore with
  point-in-time recovery: what does it create, and how do you get the good data back into
  `saa-orders`?
- The board's next question: "What happens if us-east-1 is down for a day?" Which of the four
  disaster recovery strategies fits an order platform, and what would you add to this
  configuration for it?
