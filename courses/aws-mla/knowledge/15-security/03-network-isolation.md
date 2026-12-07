---
title: Network isolation and data exfiltration controls
minutes: 20
objectives:
  - Choose between VPC placement, network isolation mode, Studio VPC only mode and notebook settings for each workload
  - Prevent data exfiltration with endpoint policies, bucket policies and egress controls
  - Keep foundation model and agent traffic private
  - Troubleshoot connectivity failures caused by security controls with Flow Logs, Reachability Analyzer and policy review
key_points:
  - "VpcConfig puts a workload's network interfaces in your subnets; network isolation removes the container's network access and AWS credentials entirely while SageMaker AI still moves data and artifacts"
  - "Studio VPC only mode and notebooks without direct internet access keep interactive work inside your VPC, which then needs endpoints or controlled egress"
  - "Endpoint policies limit what the VPC can reach (your organization's buckets only); bucket policies with aws:SourceVpce limit who can reach the data"
  - "Bedrock, SageMaker Runtime and other services have PrivateLink endpoints; AgentCore Runtime can run in your VPC"
  - "Most connectivity failures in locked-down VPCs come from a missing endpoint or route, a security group, private DNS, or a policy condition the request doesn't meet"
pretest: [sc-network-isolation, sc-studio-vpc-only]
labs: [secure-ml-data]
---

Running ML in private subnets with VPC endpoints was covered in the provisioning module. This
lesson adds the controls that stop data from leaving and that keep untrusted code contained.

## Isolation options

| Option | Applies to | What it does |
|---|---|---|
| `VpcConfig` | Jobs, models, Bedrock batch and customization jobs | Network interfaces in your subnets; your routes, security groups and endpoints apply |
| **Network isolation** (`EnableNetworkIsolation`) | Training and tuning jobs, models | The container can make no outbound calls, not even to S3, and gets no AWS credentials. SageMaker AI downloads data and artifacts and uploads outputs with the execution role, outside the container |
| Studio **VPC only** | Studio domains | All app traffic goes through your VPC instead of SageMaker AI's internet access |
| `DirectInternetAccess: Disabled` and `RootAccess: Disabled` | Notebook instances | No direct internet from the notebook, and users can't change the system |
| AgentCore Runtime network mode `VPC` | Agents | The agent reaches private tools and data through your VPC |

Network isolation is the strongest containment for code you don't fully trust, such as third-party
or marketplace algorithms (which require it). In distributed training, isolated containers can still
talk to their peers. Inference code that needs to call other services at run time (a feature
store, a database) can't use isolation; give that model a VPC configuration and tightly scoped
endpoints instead.

```question
id: sc-q-isolation-credentials
prompt: After network isolation was enabled on a model, its inference code fails when it calls DynamoDB to look up customer features, although the execution role allows dynamodb:GetItem. What is happening?
choices:
  - text: Isolated containers have no network access and no AWS credentials, so the call can't succeed; pass features in the request, or run the model in a VPC without isolation and use a DynamoDB endpoint
    correct: true
  - text: The execution role needs dynamodb:Query as well
    why: Permissions don't matter when the container can't reach the service or obtain credentials.
  - text: DynamoDB doesn't support VPC endpoints
  - text: The endpoint needs a larger instance
explanation: Network isolation is all or nothing for the container; choose it for models that need nothing but their inputs.
```

## Stopping data from leaving

```mermaid
flowchart LR
  subgraph VPC[ML VPC with private subnets]
    JOB[Jobs and notebooks] --> GW[S3 gateway endpoint<br/>policy - own organization only]
    JOB --> IF[Interface endpoints<br/>policy - approved actions]
    JOB --> NAT[NAT and Network Firewall<br/>allowed domains only]
  end
  GW --> B[(Company buckets<br/>policy - this endpoint only)]
  IF --> SVC[SageMaker AI, Bedrock, KMS, STS]
  NAT --> REPO[Approved package mirrors]
```

- **Endpoint policies** decide what can be reached through an endpoint. On the S3 gateway
  endpoint, allow only resources in your organization (`aws:ResourceOrgID`) so code in the VPC
  can't copy data to someone else's bucket.
- **Bucket policies** decide where data can be read from: deny requests that don't come through
  your endpoint (`aws:SourceVpce`) or your organization (`aws:PrincipalOrgID`), with explicit
  exceptions for administration roles.
- **Egress**: no internet path by default; where packages or external APIs are needed, use a
  NAT gateway with AWS Network Firewall domain allow lists, or private mirrors such as CodeArtifact.
- **DNS**: Route 53 Resolver DNS Firewall can block lookups of unapproved domains, a common
  exfiltration path.

```question
id: sc-q-console-upload
prompt: A bucket policy denies all access unless aws:SourceVpce equals the ML VPC's S3 endpoint. Training jobs work, but data engineers can no longer upload files from the S3 console. What is the right change?
choices:
  - text: Add a narrowly scoped exception for the data engineering role (for example with aws:PrincipalArn), or have uploads run from inside the VPC
    correct: true
  - text: Remove the bucket policy
    why: That removes the control for everyone.
  - text: Add a NAT gateway to the VPC
    why: Console requests come from the engineers' browsers over the internet, not through the VPC.
  - text: Enable S3 Transfer Acceleration
explanation: Conditions on network origin apply to every principal, so plan exceptions for the people and services that legitimately work from outside the VPC.
```

## Private access to foundation models and agents

- Interface endpoints exist for `bedrock`, `bedrock-runtime`, `bedrock-agent` and
  `bedrock-agent-runtime`, so applications in private subnets reach models, knowledge bases and
  agents without internet access. Policies can require them with `aws:SourceVpce`.
- Bedrock batch inference and customization jobs accept a VPC configuration for their S3 access.
- AgentCore Runtime in VPC mode reaches private tools; the AgentCore gateway and its policies
  decide which tools the agent may call at all.

## Troubleshooting locked-down networks

| Symptom | Where to look |
|---|---|
| Timeouts to an AWS service | Route to the endpoint (route table for S3, interface endpoint in the subnet's Availability Zone), the endpoint's security group (443 from the client), private DNS |
| AccessDenied only in the VPC | Endpoint policy, bucket policy conditions (`aws:SourceVpce`, `aws:PrincipalOrgID`), KMS key policy |
| AccessDenied only outside the VPC | Policies that require the VPC endpoint, working as designed |
| Container can't reach anything | Network isolation is on |
| Studio apps fail to start in VPC only mode | Missing endpoints for SageMaker API, runtime, STS or S3, or security group rules between apps |

Tools: **VPC Flow Logs** show accepted and rejected traffic on each network interface,
**Reachability Analyzer** tests the path between two resources and names the blocking component,
**Network Access Analyzer** finds unintended paths, and **CloudTrail** shows which principal was
denied and why.

```card
id: sc-c-isolation-options
front: VpcConfig versus network isolation?
back: VpcConfig places the workload's network interfaces in your subnets so your routes, security groups and endpoints control its traffic. Network isolation blocks all outbound traffic from the container (only peers in distributed training) and gives it no AWS credentials; SageMaker AI still moves data and artifacts with the execution role.
```

```card
id: sc-c-exfiltration-controls
front: Which controls stop data leaving an ML VPC?
back: Endpoint policies restricted to your organization's resources (aws:ResourceOrgID), bucket policies that require your endpoint or organization (aws:SourceVpce, aws:PrincipalOrgID), no default internet route, NAT with Network Firewall domain allow lists where egress is needed, DNS Firewall, and network isolation for untrusted containers.
```

```reflect
prompt: "A bank asks you to run a vendor's proprietary model, which you can't inspect, on its customer data. How would you contain it?"
answer: "Run it as a SageMaker AI model and training job with network isolation, so the container has no network or AWS credentials, inside a VPC so data and artifact transfers use your subnets and S3 endpoint; KMS keys on volumes and outputs; an execution role limited to the input and output prefixes; endpoint and bucket policies restricted to the organization and the endpoint; CloudTrail and data events for invocations; and the application calling it privately through the sagemaker.runtime interface endpoint."
```
