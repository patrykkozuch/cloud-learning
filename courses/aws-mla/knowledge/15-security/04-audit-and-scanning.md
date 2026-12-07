---
title: Auditing ML systems and securing pipelines
minutes: 25
objectives:
  - Record who did what to ML resources and data with CloudTrail management and data events and Bedrock invocation logs
  - Check ML resources continuously with AWS Config, Trusted Advisor and IAM Access Analyzer
  - Scan container images, code, dependencies and infrastructure as code in CI/CD with Amazon Inspector
  - Protect the build and release path, including secrets, artifacts and model files
key_points:
  - "CloudTrail logs control-plane calls (CreateEndpoint, CreateTrainingJob, InvokeModel, Converse) as management events by default; SageMaker AI InvokeEndpoint and Bedrock knowledge base, agent and guardrail calls are data events you must enable"
  - "CloudTrail shows who called an API, not the prompt or payload; Bedrock invocation logs and endpoint data capture record content and need the same protection as the data"
  - "AWS Config rules (such as sagemaker-notebook-no-direct-internet-access and sagemaker-model-isolation-enabled) detect misconfigurations continuously and can trigger Systems Manager remediation"
  - "Amazon Inspector scans ECR images continuously and, with code security, scans source, dependencies and IaC in GitHub and GitLab; CodeGuru Security has ended"
  - "Secure pipelines use least-privilege roles per stage, secrets from Secrets Manager, encrypted artifacts, immutable image digests and safe model formats"
pretest: [sc-cloudtrail-invoke, sc-inspector-images]
---

Prevention fails sometimes, so you also need to see what happened, detect drift from your
standards and keep vulnerable code out of production.

## Audit trails

| Source | Records | Notes |
|---|---|---|
| **CloudTrail management events** | Control-plane API calls: who created, changed or deleted jobs, endpoints, models, guardrails and keys; Bedrock InvokeModel and Converse calls | On by default (90 days in Event history); create an organization trail to keep them |
| **CloudTrail data events** | SageMaker AI `InvokeEndpoint` (resource type `AWS::SageMaker::Endpoint`), Bedrock `Retrieve`, `RetrieveAndGenerate`, `InvokeAgent`, `InvokeFlow`, `ApplyGuardrail`, S3 object reads and writes | Off by default; enable with advanced event selectors on a trail, at extra cost |
| **Bedrock model invocation logs** | Prompts, responses, token counts and metadata | Off by default; to S3 or CloudWatch Logs |
| **Endpoint data capture** | Request and response payloads, sampled | Encrypt with KMS; set retention |
| VPC Flow Logs, S3 server access logs | Network flows; object access | Network and data forensics |

Good practice: an **organization trail** delivered to a separate log archive account, with log
file integrity validation, KMS encryption, S3 Object Lock for retention and restricted read
access. Query trails with Athena or send them to CloudWatch Logs for alarms.

:::note CloudTrail Lake
CloudTrail Lake stopped accepting new customers on 31 May 2026. Trails are unaffected; AWS
recommends Amazon CloudWatch for new centralized log analytics.
:::

```question
id: sc-q-who-deleted
prompt: A production endpoint disappeared overnight. How do you find out who deleted it and from where?
choices:
  - text: Search CloudTrail for the DeleteEndpoint management event, which shows the principal, time, source IP and user agent
    correct: true
  - text: Check the endpoint's CloudWatch metrics
    why: Metrics stop when the endpoint goes away but don't say who deleted it.
  - text: Enable CloudTrail data events now and wait
    why: DeleteEndpoint is a management event, already logged; data events cover invocations.
  - text: Read the model container's logs
explanation: Control-plane changes are always in CloudTrail; an organization trail keeps them beyond the 90 days of Event history.
```

## Continuous compliance

| Service | What it does for ML |
|---|---|
| **AWS Config** | Records resource configurations and evaluates rules such as `sagemaker-model-isolation-enabled`, `sagemaker-notebook-no-direct-internet-access`, `sagemaker-notebook-instance-kms-key-configured` and `sagemaker-endpoint-configuration-kms-key-configured`; conformance packs deploy sets of rules; remediation runs Systems Manager Automation |
| AWS Security Hub CSPM (beyond the exam) | Runs security controls such as SageMaker.1 to SageMaker.25 on top of Config across accounts, and aggregates findings from Inspector, Macie and other services |
| **AWS Trusted Advisor** | Account-wide checks for security (open security groups, exposed access keys, public buckets), cost, fault tolerance and service quotas |
| Amazon GuardDuty (beyond the exam) | Detects threats such as compromised credentials and unusual data access from CloudTrail, VPC Flow Logs and DNS logs |
| **IAM Access Analyzer** | Finds resources shared outside your organization, unused access, and policy errors |

## Scanning code and images

| What | How |
|---|---|
| Container images in ECR | **Amazon Inspector enhanced scanning**: operating system and language packages, on push and continuously as new CVEs appear. Basic scanning covers operating system packages on push |
| Images in the build, before pushing | Inspector's SBOM generator and CI/CD plugins, failing the build above a severity threshold |
| Source code, dependencies and IaC | **Amazon Inspector code security** (GA June 2025): SAST, software composition analysis and IaC scanning for GitHub and GitLab repositories |
| Lambda functions | Inspector package and code scanning |

:::warning Availability
Amazon CodeGuru Security ended on 20 November 2025, and CodeGuru Reviewer closed to new customers
on 7 November 2025. Use Amazon Inspector code security for new projects. The MLA-C02 exam guide
still lists CodeGuru for scanning code in CI/CD, so recognize it on the exam: CodeGuru Reviewer
flagged code quality and security issues in repositories and pull requests, and CodeGuru Security
ran static security scans in pipelines. If a question offers CodeGuru for code scanning but not
Inspector, CodeGuru is the intended answer.
:::

## Securing the build and release path

- **Roles per stage**: the build role can push images and artifacts; only the deployment role in
  each account can update endpoints; approvals use a separate release role.
- **Secrets**: from Secrets Manager or Parameter Store through the buildspec `secrets-manager`
  section, never in plaintext variables or the repository.
- **Artifacts**: encrypted artifact buckets; images referenced by **digest** with immutable tags,
  optionally signed and verified before deployment.
- **Model files**: pickle-based formats (many `.pkl`, `.pt` and `.joblib` files) can run code when
  loaded. Prefer safetensors, load untrusted models only in isolated environments and record
  checksums and lineage in the model registry.
- **Dependencies**: pin versions, mirror them in CodeArtifact and scan them.

```question
id: sc-q-pickle-model
prompt: A data scientist wants to deploy a fine-tuned model downloaded from a public model hub as a pickle file. What is the main security concern, and how is it reduced?
choices:
  - text: Loading a pickle can execute arbitrary code; prefer safetensors weights from trusted publishers, verify checksums and test the model in an isolated environment
    correct: true
  - text: Pickle files are slower to load, so use a larger instance
  - text: Pickle files can't be stored in S3
  - text: The only risk is licensing
    why: Licensing matters too, but code execution on load is the security risk.
explanation: Model artifacts are code-like supply chain inputs; treat them with the same scrutiny as dependencies.
```

```card
id: sc-c-audit-sources
front: Which log answers which audit question in an ML system?
back: Who created, changed or deleted resources - CloudTrail management events. Who invoked an endpoint, knowledge base, agent or guardrail - CloudTrail data events (enable them). What was sent to and returned by a model - Bedrock invocation logs or endpoint data capture. Network paths - VPC Flow Logs.
```

```card
id: sc-c-scanning
front: How do you scan an ML project's code and containers on AWS in 2026?
back: Amazon Inspector - enhanced ECR scanning for images (continuous), SBOM generator and CI/CD plugins in the build, code security for SAST, dependency and IaC scanning in GitHub or GitLab, and Lambda scanning. CodeGuru Security has ended.
```

```reflect
prompt: "An auditor asks how you would prove that no production model ran without network isolation in the last year, and who changed endpoint settings. What evidence would you show?"
answer: "AWS Config history and the sagemaker-model-isolation-enabled rule's compliance timeline (or Security Hub control SageMaker.5) for every model; preventive IAM or SCP statements using sagemaker:NetworkIsolation; the organization CloudTrail trail with integrity validation for CreateModel, CreateEndpointConfig and UpdateEndpoint events, showing principals and times; and pipeline records linking each deployed model version to its approval."
```
