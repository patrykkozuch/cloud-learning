---
title: NAT gateways and VPC endpoints
minutes: 25
objectives:
  - Give private subnets outbound-only internet access with NAT gateways, designed for high availability
  - Reach S3 and DynamoDB privately and for free with gateway endpoints
  - Reach other AWS services and partner services privately with interface endpoints (AWS PrivateLink)
  - Restrict what flows through an endpoint with endpoint policies and resource policy conditions
key_points:
  - A zonal NAT gateway lives in one AZ's public subnet with an Elastic IP; use one per AZ and route each AZ to its own
  - A regional NAT gateway spans AZs automatically and needs no public subnet
  - NAT gateways allow outbound connections only, and you pay per hour plus per GB processed
  - Gateway endpoints (S3 and DynamoDB only) are free, work through route tables and serve only the VPC itself
  - Interface endpoints are ENIs with private IPs and security groups; they cost per hour per AZ plus per GB and are reachable from on premises
  - Endpoint policies limit what can be done through an endpoint; aws:SourceVpce in a bucket policy limits a bucket to that endpoint
pretest: [vpc-nat-ha, vpc-s3-gateway-cost]
labs: [private-endpoints]
---

Instances in private subnets often still need to reach something outside the VPC: operating
system updates on the internet, or AWS service APIs such as S3, Secrets Manager or SQS. There are
two ways out: **NAT** for the internet, and **VPC endpoints** for AWS services without leaving
the AWS network.

## NAT gateways

A **NAT gateway** lets instances in private subnets **start** connections to the internet, and
receive the replies, while nobody on the internet can start a connection to them. It is a
managed service that scales automatically up to 100 Gbps; you pay per hour and per GB processed.

| Type | How it works | High availability |
|---|---|---|
| **Zonal** (public) | Created in a **public subnet** of one AZ with an Elastic IP; private route tables send `0.0.0.0/0` to it | Redundant **within** its AZ only: create one per AZ and point each AZ's private route table at the NAT gateway in the same AZ |
| **Regional** (public, since late 2025) | One NAT gateway ID for the VPC that expands automatically into the AZs where you have workloads; it needs no public subnet | Built in across AZs (expanding into a new AZ can take up to an hour) |
| **Private** | No Elastic IP; translates to a private address, for traffic to other VPCs or on premises through Transit Gateway or a virtual private gateway | Zonal, like the public zonal type |

:::exam
"Private instances need to download patches, and the solution must be highly available" →
NAT gateways in **each AZ** (or a regional NAT gateway), not a single NAT gateway: if its AZ
fails, every private subnet loses internet access, and cross-AZ traffic costs extra in the
meantime. A **NAT instance** (an EC2 instance with source/destination check disabled) is the
legacy, self-managed alternative — only pick it for very low cost or when you need to run your
own software on it.
:::

NAT gateways do not support security groups (the network ACL of their subnet applies), cannot be
used for inbound connections, and are not needed for IPv6: an **egress-only internet gateway**
gives IPv6 instances outbound-only access.

## Gateway endpoints

Traffic from private subnets to S3 through a NAT gateway works, but you pay NAT processing for
every gigabyte. A **gateway endpoint** sends that traffic straight to the service instead:

- Only for **Amazon S3 and Amazon DynamoDB**, in the **same Region** as the VPC.
- **No charge.** It adds a route for the service's **prefix list** to the route tables you choose.
- Reachable only from inside the VPC: not from on premises over VPN or Direct Connect, and not
  from peered VPCs.

```mermaid
flowchart LR
  subgraph vpc[VPC]
    app[EC2 in private subnet] --> rt{{Route table<br/>pl-s3 → vpce-gw<br/>0.0.0.0/0 → NAT}}
  end
  rt -- "S3 traffic, free" --> s3[(Amazon S3)]
  rt -- "other internet traffic, per GB" --> nat[NAT gateway] --> internet((Internet))
```

```question
id: vpc-dynamodb-private
prompt: >-
  EC2 instances in private subnets write large volumes of data to Amazon DynamoDB in the same
  Region through a NAT gateway. The NAT gateway's data processing charges are high. What is the
  MOST cost-effective way to reduce them?
choices:
  - text: Create a gateway VPC endpoint for DynamoDB and associate it with the private subnets' route tables
    correct: true
  - text: Create an interface VPC endpoint for DynamoDB in each AZ
    why: It also avoids the NAT gateway, but interface endpoints cost per hour and per GB; the gateway endpoint is free.
  - text: Replace the NAT gateway with a NAT instance
    why: Still pays for the traffic path and adds operational work.
  - text: Move the instances to public subnets
    why: Removes the NAT cost but exposes the instances; it is not a private path.
explanation: Gateway endpoints exist for S3 and DynamoDB only and are free of charge.
```

## Interface endpoints and AWS PrivateLink

An **interface endpoint** puts an elastic network interface with a private IP into each subnet
you choose (one per AZ for high availability). Requests to the service go to that private IP and
travel over **AWS PrivateLink**, never over the internet.

- Available for most AWS services (Secrets Manager, SQS, SSM, KMS, ECR, CloudWatch, STS…) and
  also for S3.
- **Private DNS** makes the service's normal hostname (`secretsmanager.us-east-1.amazonaws.com`)
  resolve to the endpoint's private IPs, so applications need no changes. It requires the VPC's
  DNS support and DNS hostnames attributes.
- Protected by a **security group**: allow HTTPS (443) from the clients that should use it.
- Billed per hour per AZ and per GB.
- Reachable from **on premises** (over Direct Connect or VPN) and from peered or
  Transit Gateway-connected VPCs — which gateway endpoints are not. That is why S3 has both types.
- Since late 2025, interface endpoints can also reach **select AWS services in other Regions**,
  without cross-Region peering.

PrivateLink also works for **your own services**: a provider puts the service behind a Network
Load Balancer and publishes it as an **endpoint service**; consumers in other VPCs or accounts
create interface endpoints to it. Traffic flows one way, consumer to provider, and the two VPCs
may even have **overlapping CIDRs** — nothing is routed between them. SaaS vendors on AWS use the
same mechanism.

| | Gateway endpoint | Interface endpoint |
|---|---|---|
| Services | S3, DynamoDB | Most AWS services, S3, endpoint services, Marketplace partners |
| How traffic gets there | Route table entry (prefix list) | DNS → private IP of an ENI |
| Cost | Free | Per hour per AZ + per GB |
| Security group | No (use endpoint policy) | Yes, plus endpoint policy |
| From on premises / other VPCs | No | Yes |

## Endpoint policies and resource conditions

An **endpoint policy** is a resource policy on the endpoint itself. It does not grant
permissions; it limits what can be done **through** the endpoint. A typical use: allow only the
company's own buckets, so that a compromised instance cannot copy data to an attacker's bucket
through the endpoint.

The other side of the lock is the resource. A bucket policy that **denies** requests unless
`aws:SourceVpce` equals the endpoint ID makes the bucket usable only through that endpoint.

```json
{
  "Statement": [{
    "Sid": "OnlyThroughOurEndpoint",
    "Effect": "Deny",
    "Principal": "*",
    "Action": "s3:*",
    "Resource": ["arn:aws:s3:::acme-artifacts", "arn:aws:s3:::acme-artifacts/*"],
    "Condition": {"StringNotEquals": {"aws:SourceVpce": "vpce-0a1b2c3d4e5f67890"}}
  }]
}
```

:::warning
`aws:SourceIp` does not match requests that arrive through a VPC endpoint — they carry private
addresses. Use `aws:SourceVpce` (one endpoint) or `aws:SourceVpc` (any endpoint in a VPC)
instead. And test a deny-unless-endpoint policy carefully: it also locks out administrators
working from the console.
:::

```card
id: c-vpc-gateway-vs-interface
front: Gateway endpoint vs interface endpoint — the four differences that matter?
back: "Gateway: S3/DynamoDB only, route table entry, free, VPC-only. Interface: most services, ENI with private IP and security group, paid per hour and GB, reachable from on premises and other VPCs."
```

```question
id: vpc-onprem-s3-private
prompt: >-
  Servers in a corporate data center must upload files to Amazon S3 over an existing AWS Direct
  Connect connection to a VPC, without using the public internet. Which solution meets this
  requirement?
choices:
  - text: Create an S3 interface endpoint in the VPC and have the servers use its endpoint-specific DNS name
    correct: true
  - text: Create an S3 gateway endpoint in the VPC and add a route for it on the on-premises router
    why: Gateway endpoints cannot be used from outside the VPC.
  - text: Send the traffic through a NAT gateway in the VPC
    why: NAT gateways go to the internet and do not accept traffic from on premises for that purpose.
  - text: Enable S3 Transfer Acceleration on the bucket
    why: Acceleration uses edge locations over the internet.
explanation: Interface endpoints have private IPs that on-premises networks can reach over Direct Connect or VPN.
```

```reflect
prompt: A security review asks for "no internet access at all" from a VPC whose instances use S3, Secrets Manager and CloudWatch Logs. Describe the network you would build and what it costs.
answer: >-
  Private subnets only, with no internet gateway, NAT gateway or 0.0.0.0/0 routes. A free gateway
  endpoint for S3 on the private route tables, and interface endpoints for Secrets Manager and
  CloudWatch Logs (plus SSM endpoints if you manage instances with Session Manager) in each AZ,
  with private DNS and a security group allowing 443 from the VPC. Endpoint policies and bucket
  policies with aws:SourceVpce limit data to company resources. Interface endpoints cost per hour
  per AZ plus per GB, so the price grows with the number of services and AZs.
```
