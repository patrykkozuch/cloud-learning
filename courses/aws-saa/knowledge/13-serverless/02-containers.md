---
title: Containers on ECS, EKS and Fargate
minutes: 25
objectives:
  - Choose between Amazon ECS and Amazon EKS for a container workload
  - Choose Fargate, EC2 or managed instances as the capacity for containers, including Spot
  - Give containers IAM permissions, load balancing and auto scaling
  - Store and secure images in Amazon ECR
key_points:
  - ECS is AWS's own container orchestrator; EKS runs upstream Kubernetes — choose EKS for Kubernetes tooling and portability
  - Fargate runs containers without servers to manage; EC2 capacity gives control, GPUs and Reserved or Spot pricing
  - Fargate Spot and Spot capacity providers cut costs for interruption-tolerant tasks
  - Task IAM roles give each task its own permissions; the task execution role pulls images and secrets
  - ECR stores images with scanning, encryption and cross-Region replication; ECS Express Mode replaces App Runner for simple web services
pretest: [ecs-fargate-no-servers, eks-kubernetes]
---

Containers package an application with its dependencies, start in seconds and pack densely
onto hosts. AWS offers two orchestrators and several kinds of capacity to run them on.

## Orchestrators

| | Amazon ECS | Amazon EKS |
|---|---|---|
| What | AWS's own orchestrator, deeply integrated with AWS | Managed upstream **Kubernetes** control plane |
| Concepts | Task definitions, tasks, services, clusters | Pods, deployments, services, namespaces |
| Choose it when | You want the simplest path on AWS | You use Kubernetes already, need its ecosystem (Helm, operators), or want portability across clouds and on premises |

In ECS, a **task definition** describes containers (image, CPU, memory, ports, environment,
secrets, roles); a **service** keeps a desired number of tasks running, replaces failed ones,
registers them with a load balancer and scales them with **Service Auto Scaling**.

**ECS Express Mode** deploys a container image as a web service in one call — Fargate service,
Application Load Balancer, auto scaling and networking included. AWS App Runner, the earlier
"simple web service" option, is no longer open to new customers and recommends Express Mode.

## Capacity

- **AWS Fargate** — serverless capacity for ECS and EKS. You specify CPU and memory per task or
  pod; AWS runs and patches the hosts. Pay per vCPU and GB per second. **Fargate Spot** runs
  interruption-tolerant tasks at a large discount.
- **EC2 instances** — you manage (or let AWS manage) a fleet in the cluster: needed for GPUs,
  special instance types, daemon-like agents, or to use Reserved Instances and Savings Plans on
  steady loads. **Capacity providers** link the cluster to Auto Scaling groups (including Spot)
  and scale them with the tasks. **ECS Managed Instances** and **EKS Auto Mode** let AWS choose,
  patch and scale the instances for you.
- **Mixing**: a capacity provider strategy can place a base of tasks on Fargate and the rest on
  Fargate Spot, for example.

```question
id: ecs-spot-batch
domain: cost
prompt: >-
  A company runs nightly data-processing tasks on Amazon ECS with Fargate. The tasks checkpoint
  their progress and can be restarted at any time. How can costs be cut with the LEAST effort?
choices:
  - text: Use a capacity provider strategy that runs the tasks on Fargate Spot
    correct: true
  - text: Move the tasks to Lambda
    why: Tasks that run longer than 15 minutes do not fit Lambda.
  - text: Buy EC2 Reserved Instances
    why: Fargate is not covered by Reserved Instances (Compute Savings Plans would apply), and the tasks only run at night.
  - text: Increase the task memory
    why: Raises the price per task.
explanation: Fargate Spot runs interruption-tolerant tasks at a deep discount with no infrastructure to manage.
```

## Permissions, networking and images

- The **task role** (ECS) or **IAM roles for service accounts / EKS Pod Identity** (EKS) give each
  task or pod its own AWS permissions — never put access keys in images.
- The **task execution role** lets ECS pull images from ECR and read secrets from Secrets Manager
  or Parameter Store to inject as environment variables.
- With `awsvpc` networking (required on Fargate), each task gets its own network interface and
  **security group**.
- An **Application Load Balancer** routes to tasks by path or host, with dynamic ports on EC2
  capacity; Service Connect and Cloud Map handle service-to-service discovery.
- **Amazon ECR** stores images privately with encryption, **image scanning** for
  vulnerabilities, lifecycle policies to expire old images, and **cross-Region and cross-account
  replication**. Pulling from private subnets needs a NAT gateway or VPC endpoints for ECR
  (`ecr.api`, `ecr.dkr`) and S3.

:::exam
"Containers without managing servers" → **Fargate**. "Already uses Kubernetes" or "needs
Kubernetes tooling" → **EKS**. "GPU containers" or "use Reserved Instances" → **EC2 capacity**.
"Each container needs different AWS permissions" → **task roles** (EKS: Pod Identity / IRSA).
"Cheapest for interruptible tasks" → **Fargate Spot** or Spot capacity providers.
:::

```card
id: c-ecs-roles
front: ECS task role vs task execution role?
back: The task role is what the application in the container uses to call AWS APIs. The task execution role is what ECS uses to pull the image from ECR, send logs and fetch secrets for the task.
```

```question
id: ecs-private-pull
prompt: >-
  ECS tasks on Fargate run in private subnets without a NAT gateway and fail to start with errors
  pulling their images from Amazon ECR. What should be added?
choices:
  - text: Interface VPC endpoints for ecr.api and ecr.dkr, and an S3 gateway endpoint
    correct: true
  - text: Public IP addresses on the tasks
    why: Public IPs do not work without a route to an internet gateway, and they expose the tasks.
  - text: A larger task CPU size
    why: Size does not affect image pulls.
  - text: An ECR lifecycle policy
    why: Lifecycle policies expire old images.
explanation: Private image pulls need the ECR API and Docker endpoints plus S3, where image layers are stored.
```

```reflect
prompt: A team of five developers asks whether to run their new microservices on ECS or EKS. Nobody on the team knows Kubernetes. What would you recommend and why?
answer: >-
  ECS on Fargate (or ECS Express Mode for simple web services): no control plane or nodes to
  operate, native IAM, load balancer and CloudWatch integration, and far less to learn. EKS pays
  off when the organization already runs Kubernetes, needs its ecosystem or must run the same
  platform on premises or in other clouds. The decision can be revisited — container images and
  CI pipelines carry over.
```
