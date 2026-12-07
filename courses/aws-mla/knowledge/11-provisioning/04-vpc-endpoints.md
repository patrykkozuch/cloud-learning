---
title: Running ML in private subnets
minutes: 20
objectives:
  - Attach training jobs, processing jobs, models and Studio to private VPC subnets
  - Choose the gateway and interface VPC endpoints each workload needs
  - Size subnets and configure security groups for distributed training and endpoints
  - Troubleshoot connectivity failures in VPC-attached ML workloads
key_points:
  - "A VpcConfig (subnets and security groups) attaches SageMaker AI jobs and models to your VPC through network interfaces"
  - "Private subnets without a NAT gateway need VPC endpoints: an S3 gateway endpoint plus interface endpoints for every AWS API the code calls"
  - "Control plane and data plane are separate services: sagemaker.api versus sagemaker.runtime, bedrock versus bedrock-runtime and bedrock-agent-runtime"
  - "Distributed training needs a self-referencing security group rule; large jobs need subnets with free IP addresses in several Availability Zones"
  - "A model in a VPC controls what the container can reach; private invocation needs the runtime interface endpoint"
pretest: [pv-s3-gateway-endpoint, pv-runtime-interface-endpoint]
---

Regulated companies often require that training data, model artifacts and inference traffic
never cross the public internet. The usual design: private subnets with no route to the
internet, and **VPC endpoints** for every AWS service the workload calls.

```mermaid
flowchart LR
  subgraph VPC[Your VPC, private subnets]
    APP[Application or Lambda] --> RT[Interface endpoint<br/>sagemaker.runtime]
    APP --> BR[Interface endpoint<br/>bedrock-runtime]
    JOB[Training job<br/>network interfaces] --> GW[S3 gateway endpoint]
    JOB --> OTHER[Interface endpoints<br/>sts, kms, secretsmanager]
  end
  RT --> EP[SageMaker AI endpoint]
  BR --> BED[Amazon Bedrock]
  GW --> S3[(Amazon S3)]
```

## Attaching workloads to a VPC

| Workload | Setting | Effect |
|---|---|---|
| Training, processing and tuning jobs | `VpcConfig` with subnets and security groups | Instances get network interfaces in your subnets; data and code traffic follows your routes |
| Models (real-time and batch) | `VpcConfig` on the model | The container can reach private resources such as a database |
| Studio domains | VPC-only network access | Notebook traffic goes through your VPC, which needs endpoints for every service users call |
| Bedrock batch inference and customization jobs | `vpcConfig` on the job | The job reads and writes S3 through your VPC |
| AgentCore Runtime | Network mode `VPC` | The agent reaches private tools and data |

Putting a model in a VPC changes what the **container** can reach. It doesn't make the
invocation path private: callers still use the SageMaker Runtime API, so private callers need
the runtime interface endpoint, and policies can require it with the `aws:SourceVpce` condition
(module 15).

## Gateway and interface endpoints

| Type | Services | How it works | Cost |
|---|---|---|---|
| **Gateway endpoint** | Amazon S3, DynamoDB | A route in the subnet's route table | No charge |
| **Interface endpoint** (AWS PrivateLink) | Most other services | Network interfaces with private IPs in your subnets, private DNS, security groups | Hourly per Availability Zone plus per GB |

Common interface endpoints for ML, named `com.amazonaws.<region>.<service>`:

| Service | Used for |
|---|---|
| `sagemaker.api` | Control plane: CreateTrainingJob, CreateEndpoint, DescribeModelPackage |
| `sagemaker.runtime` | InvokeEndpoint and its asynchronous and streaming variants |
| `sagemaker.featurestore-runtime` | Online feature store reads and writes |
| `bedrock` and `bedrock-runtime` | Bedrock control plane, and model inference |
| `bedrock-agent` and `bedrock-agent-runtime` | Knowledge base management, and retrieval |
| `sts`, `kms`, `secretsmanager`, `logs`, `monitoring` | Credentials, encryption, secrets and observability calls from your code |
| `codeartifact.api` and `codeartifact.repositories` | Installing Python packages from a private repository |

An **endpoint policy** on each endpoint can restrict which actions and resources are reachable
through it, for example only the company's buckets through the S3 gateway endpoint.

```question
id: pv-q-invoke-private
prompt: A team set a VpcConfig on its SageMaker AI model and assumes that all invocations of the endpoint are now private. Callers run in private subnets with no internet access. What else is needed for them to invoke the endpoint?
choices:
  - text: An interface VPC endpoint for sagemaker.runtime, optionally with a policy condition that requires it
    correct: true
  - text: Nothing; the model's VpcConfig covers invocations
    why: The VpcConfig controls the container's outbound network, not the invocation path.
  - text: An S3 gateway endpoint
  - text: A public subnet for the endpoint
explanation: InvokeEndpoint is a call to the SageMaker Runtime service, which private callers reach through its PrivateLink endpoint.
```

## Security groups and subnets

- **Distributed training**: instances exchange gradients over their network interfaces, so the
  job's security group needs an inbound rule that allows traffic from **itself**.
  Inter-container traffic encryption can encrypt that traffic, at some cost in training time.
- **Interface endpoints** need a security group that allows HTTPS (443) from the workloads.
- **IP addresses**: each instance consumes addresses in your subnets. Large jobs and endpoints
  need subnets with enough free addresses, and subnets in several Availability Zones help both
  capacity and resilience.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Job fails while downloading data from S3 | No route to S3 | S3 gateway endpoint in the route table (or a NAT gateway); check its endpoint policy |
| Distributed job hangs at startup | Instances can't reach each other | Self-referencing security group rule |
| "Insufficient free IP addresses" | Subnet too small | Larger subnets, several Availability Zones |
| Training code times out calling STS or Secrets Manager | No path to the service | Interface endpoint with private DNS; allow 443 in its security group |
| `pip install` fails at startup | No internet access | Build dependencies into the image, or use CodeArtifact through its endpoints |
| AccessDenied only inside the VPC | Endpoint policy, or a bucket policy keyed on `aws:SourceVpce` | Align the policies |

```question
id: pv-q-pip-private
prompt: A training script installs Python packages with pip when the job starts. After the job moved to private subnets with no internet access, it fails at startup. What is the best fix?
choices:
  - text: Pre-install the packages in the training image, or install them from an AWS CodeArtifact repository reached through its VPC endpoints
    correct: true
  - text: Add a public IP address to the training instances
    why: Training instances don't take public IPs, and the requirement is no internet access.
  - text: Increase the job's maximum runtime
  - text: Turn off the VPC configuration for training
    why: That removes the network controls the company requires.
explanation: Private jobs should get dependencies from the image or from a private package repository, not from the internet.
```

```card
id: pv-c-gateway-vs-interface
front: Gateway endpoint or interface endpoint?
back: Gateway endpoints exist only for S3 and DynamoDB, work through route tables and cost nothing. Interface endpoints (PrivateLink) serve most other services through private IPs in your subnets, with security groups, private DNS and hourly plus per-GB charges.
```

```card
id: pv-c-ml-endpoint-services
front: Which VPC endpoints does a private ML workload typically need?
back: S3 gateway endpoint; sagemaker.api (control plane) and sagemaker.runtime (invocations); bedrock-runtime and bedrock-agent-runtime for Bedrock inference and retrieval; plus sts, kms, secretsmanager, logs and monitoring for calls from your code.
```

```reflect
prompt: "A bank moves its fraud model to private subnets with no NAT gateway. The training job reads from S3, calls Secrets Manager for a database password, and runs on four instances; a Lambda function in the same VPC invokes the endpoint. List the network pieces you'd add."
answer: "An S3 gateway endpoint on the private route tables, with a policy that allows only the bank's buckets. Interface endpoints for Secrets Manager, STS and KMS (and CloudWatch if the code publishes metrics) with private DNS and a security group allowing 443. A self-referencing rule on the training job's security group for the four instances. An interface endpoint for sagemaker.runtime for the Lambda function, with endpoint policies or IAM conditions requiring it. Subnets in at least two Availability Zones with enough free IP addresses."
```
