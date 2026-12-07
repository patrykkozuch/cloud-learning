---
title: Least-privilege access for ML
minutes: 25
objectives:
  - Map the people, services and pipelines in an ML system to the access each one needs
  - Write identity policies, execution roles and conditions that enforce least privilege and secure defaults
  - Control access to foundation models across accounts with IAM and service control policies
  - Troubleshoot access denied errors by finding the policy that caused them
key_points:
  - "Every job, endpoint, pipeline and Bedrock feature runs as a role: its trust policy names the service, its permissions name the data and keys, and callers need iam:PassRole to hand it over"
  - "SageMaker AI condition keys (sagemaker:VpcSubnets, sagemaker:NetworkIsolation, sagemaker:VolumeKmsKey, sagemaker:InstanceTypes and more) turn security standards into preventive deny statements"
  - "Tags enable attribute-based access control - aws:PrincipalTag in resource ARNs and conditions scale access to new teams without new policies"
  - "Bedrock serverless models are enabled by default, so IAM and SCPs decide which models, inference profiles and service tiers can be used"
  - "An explicit deny in any policy wins; access denied messages name the policy type (SCP, boundary, session, resource or identity policy) to fix"
pretest: [sc-passrole, sc-vpc-condition]
labs: [secure-ml-data]
---

Security questions on the exam rarely ask for a definition. They describe a team, a dataset and a
requirement, and ask which policy, role or condition meets it with the least privilege.

## Who needs what

| Principal | Typical needs | Should not have |
|---|---|---|
| Data scientists (Studio user profiles) | Read curated datasets, run notebooks, create jobs in approved subnets with approved keys and instance types, register models | Write access to raw data, approving or deploying to production, IAM changes |
| Training and processing execution roles | Read input prefixes, write output prefixes, use the KMS keys for both, write logs and metrics, pull the image from ECR | Access to other teams' data, production endpoints |
| Endpoint execution role | Read the model artifact and its key, pull the image, write logs | Training data |
| CI/CD roles (CodeBuild, CodePipeline, SageMaker Pipelines) | Build and push images, start pipelines, update endpoints in their stage, approve only through the release role | Broad administrator access |
| Bedrock service roles (knowledge bases, customization, batch inference, model import) | Read the specific source buckets, use the vector store and keys, read secrets for third-party stores | Unrelated buckets and secrets |
| Applications | sagemaker:InvokeEndpoint on one endpoint, or bedrock:InvokeModel on approved models and profiles | Control-plane actions |

## Execution roles and iam:PassRole

Every SageMaker AI job, model and pipeline, and many Bedrock features, act through a role you pass
to them:

- The role's **trust policy** lets the service principal assume it (for example
  `sagemaker.amazonaws.com` or `bedrock.amazonaws.com`).
- The role's **permissions** say what the work can touch.
- The caller needs **`iam:PassRole`** on that role, ideally with the condition
  `iam:PassedToService`. Without it, anyone allowed to create a job could borrow a powerful role.

## Turning standards into policies

SageMaker AI publishes condition keys for most security settings, so a standard such as "every
job runs in our private subnets with our keys" becomes a deny statement:

| Requirement | Condition key |
|---|---|
| Jobs, models and Studio apps run in approved subnets and security groups | `sagemaker:VpcSubnets`, `sagemaker:VpcSecurityGroupIds` |
| No outbound network access from containers | `sagemaker:NetworkIsolation` |
| Encrypt storage volumes and outputs with approved keys | `sagemaker:VolumeKmsKey`, `sagemaker:OutputKmsKey` |
| Encrypt traffic between training nodes | `sagemaker:InterContainerTrafficEncryption` |
| Only approved instance types | `sagemaker:InstanceTypes` |
| Notebooks without root access or direct internet | `sagemaker:RootAccess`, `sagemaker:DirectInternetAccess` |
| Studio domains in VPC only mode | `sagemaker:AppNetworkAccessType` |
| Separate registering from approving models | `sagemaker:ModelApprovalStatus` |
| Tag-based access | `aws:RequestTag`, `aws:ResourceTag`, `aws:PrincipalTag` |

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "RequireApprovedSubnets",
      "Effect": "Deny",
      "Action": ["sagemaker:CreateTrainingJob", "sagemaker:CreateProcessingJob"],
      "Resource": "*",
      "Condition": {
        "ForAnyValue:StringNotEquals": {
          "sagemaker:VpcSubnets": ["subnet-0a1b2c3d", "subnet-4e5f6a7b"]
        }
      }
    },
    {
      "Sid": "RequireVpcConfig",
      "Effect": "Deny",
      "Action": ["sagemaker:CreateTrainingJob", "sagemaker:CreateProcessingJob"],
      "Resource": "*",
      "Condition": {"Null": {"sagemaker:VpcSubnets": "true"}}
    },
    {
      "Sid": "RequireVolumeEncryption",
      "Effect": "Deny",
      "Action": ["sagemaker:CreateTrainingJob", "sagemaker:CreateProcessingJob"],
      "Resource": "*",
      "Condition": {"Null": {"sagemaker:VolumeKmsKey": "true"}}
    }
  ]
}
```

The `Null` statements catch requests that leave the setting out; without them, a request with no
VPC configuration would not match the subnet condition at all. Attach such statements to the data
science roles, a permissions boundary or an SCP so they apply everywhere.

## Attribute-based access control

Instead of one policy per team, tag principals and resources and compare the tags:

- `arn:aws:s3:::ml-data/${aws:PrincipalTag/team}/*` lets each role reach only its team's prefix.
- `"StringEquals": {"aws:ResourceTag/team": "${aws:PrincipalTag/team}"}` lets users manage only
  their team's endpoints and jobs.
- Deny create actions when `aws:RequestTag/team` is missing, so every new resource is tagged.

A new team then needs tags, not new policies.

```question
id: sc-q-abac-create
prompt: With ABAC in place, users can manage only resources whose team tag matches theirs. A user creates an endpoint with team=fraud while belonging to team=churn, and then can't manage it. How should creation be controlled?
choices:
  - text: Allow create actions only when aws:RequestTag/team equals ${aws:PrincipalTag/team}, and deny changing the team tag afterwards
    correct: true
  - text: Remove tags from endpoints
    why: Without tags, ABAC has nothing to compare.
  - text: Grant every user access to every team's resources
  - text: Rename the endpoint
explanation: ABAC needs rules for tags at creation and for tag changes; otherwise users can tag resources into another team's scope or out of their own.
```

## Access to foundation models

Since October 2025, Amazon Bedrock enables serverless foundation models by default (Anthropic
models still need a one-time use case form). Access is therefore decided by policies:

- **IAM** allows `bedrock:InvokeModel` (which also covers Converse) and
  `bedrock:InvokeModelWithResponseStream` on specific model, inference profile, custom model or
  application inference profile ARNs.
- **Cross-Region inference profiles** need permission on the profile and on the model in every
  Region the profile can route to; an SCP that blocks other Regions must allow those Regions for
  Bedrock.
- **SCPs** set the organization's ceiling: approved models only, approved Regions only, no long-term
  API keys, and, with `bedrock:ServiceTier`, no Priority tier where the cost isn't justified.
- Customized models are resources in your account. You can share them with other accounts in your
  organization through AWS Resource Access Manager; the receiving account copies the model to the
  Region where it will use it.

The SageMaker Model Registry shares model package groups with other accounts through a resource
policy (`PutModelPackageGroupPolicy`), so a production account can deploy approved versions without
access to the development account.

:::note SageMaker Role Manager
SageMaker Role Manager, which generated least-privilege roles for ML personas, stopped accepting
new customers on 30 July 2026. Write the same roles in infrastructure as code, and use IAM Access
Analyzer to tighten them from actual activity.
:::

## Troubleshooting access denied

```mermaid
flowchart TD
    A[Request] --> B{Explicit deny in any policy}
    B -- yes --> D[Denied]
    B -- no --> C{SCPs and RCPs allow}
    C -- no --> D
    C -- yes --> E{Identity or resource policy allows}
    E -- no --> D
    E -- yes --> F{Permissions boundary and session policy allow}
    F -- no --> D
    F -- yes --> G[Allowed]
```

1. **Read the message.** Most services now name the action, the resource and the policy type that
   denied the request ("with an explicit deny in a service control policy", "because no
   identity-based policy allows").
2. **Check the extra layers** for the resource: KMS key policies for encrypted data, bucket
   policies, VPC endpoint policies, model package group policies.
3. **Find the failed call** in CloudTrail (`errorCode` AccessDenied) to see the exact principal,
   which may be an execution role rather than the user.
4. **Test a fix** with the IAM policy simulator, then use IAM Access Analyzer to validate policies
   and remove unused permissions.

```question
id: sc-q-denied-boundary
prompt: A training job fails with AccessDenied on s3:GetObject. The execution role's policy allows the bucket, the bucket policy allows the role and the objects use SSE-S3. The message says the action was denied by a permissions boundary. What should be changed?
choices:
  - text: The permissions boundary attached to the execution role, so that it also allows reading that bucket
    correct: true
  - text: The bucket policy
    why: The bucket policy already allows the role; the boundary caps what the role's own policies can grant.
  - text: The KMS key policy
    why: SSE-S3 objects don't use a customer managed key.
  - text: The training image
explanation: A permissions boundary sets the maximum permissions of a role; an action must be allowed by both the boundary and the role's policies.
```

```card
id: sc-c-policy-evaluation
front: In what order does AWS decide whether a request is allowed?
back: An explicit deny in any applicable policy wins. Otherwise SCPs and RCPs must allow it, an identity-based or resource-based policy must allow it, and any permissions boundary and session policy must also allow it. Anything not allowed is implicitly denied.
```

```card
id: sc-c-sagemaker-condition-keys
front: Which SageMaker AI condition keys enforce secure job settings?
back: sagemaker:VpcSubnets and sagemaker:VpcSecurityGroupIds (network placement), sagemaker:NetworkIsolation, sagemaker:VolumeKmsKey and sagemaker:OutputKmsKey (encryption), sagemaker:InterContainerTrafficEncryption, sagemaker:InstanceTypes, sagemaker:RootAccess and sagemaker:DirectInternetAccess (notebooks). Add Null checks so requests can't omit the setting.
```

```reflect
prompt: "Design the roles for a team of five data scientists, a nightly training pipeline and a production endpoint that reads features from one S3 prefix. Which policies and conditions keep each one to least privilege?"
answer: "Data scientists - a Studio execution role with read access to curated prefixes, create actions allowed only with approved subnets, security groups, KMS keys and instance types (deny with Null checks), iam:PassRole only for the training role to sagemaker.amazonaws.com, and no model approval. Pipeline - a role that can start the pipeline, pass the training role and register model packages; a separate release role approves (sagemaker:ModelApprovalStatus) and deploys. Training role - read the input prefix, write the output prefix, use both keys, logs and ECR pull. Endpoint role - read the approved artifact and its key, pull the image, write logs. The application gets only sagemaker:InvokeEndpoint on that endpoint. Tags and ABAC scale this to other teams, and Access Analyzer trims unused permissions."
```
