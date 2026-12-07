---
title: Infrastructure as code for ML
minutes: 25
objectives:
  - Define SageMaker AI resources in CloudFormation or the AWS CDK, and recognize their Terraform equivalents
  - Share values between stacks and roll out endpoint changes safely
  - Deploy baselines across accounts with StackSets and offer governed self-service with Service Catalog
  - Protect data resources, preview changes and detect drift
key_points:
  - "CloudFormation types such as AWS::SageMaker::Model, EndpointConfig and Endpoint mirror the API; changing a model or configuration replaces it"
  - "AWS::SageMaker::Endpoint accepts a DeploymentConfig for canary, linear or rolling updates with alarm-based rollback"
  - "The AWS CDK writes CloudFormation in Python, TypeScript and other languages with reusable constructs; Terraform is a common third-party alternative"
  - "Exports and Fn::ImportValue share values between stacks; StackSets deploy across accounts and Regions; Service Catalog offers approved templates"
  - "Preview with change sets, retain data with DeletionPolicy, find manual edits with drift detection, and resolve secrets dynamically"
pretest: [pv-cfn-blue-green, pv-stacksets]
labs: [endpoint-config, stacks-quality-gate]
---

Long-lived ML resources (buckets, KMS keys, roles, feature groups, pipeline definitions,
endpoints, alarms, knowledge bases) belong in code, so every environment is built the same way
and every change is reviewed. Short-lived work, such as training jobs and pipeline runs, is
started by pipelines instead.

| Tool | You write | Notes |
|---|---|---|
| **AWS CloudFormation** | YAML or JSON templates | Stacks, change sets, StackSets, drift detection |
| **AWS CDK** | Python, TypeScript, Java, C# or Go | Synthesizes CloudFormation; reusable constructs; `cdk diff` shows changes |
| **Terraform** | HCL | Third-party; plan and apply with a state file; `aws_sagemaker_model`, `aws_sagemaker_endpoint_configuration`, `aws_sagemaker_endpoint` |
| **AWS SAM** | CloudFormation with shortcuts | Serverless APIs, such as a Lambda function in front of an endpoint |

## An endpoint in CloudFormation

```yaml
Parameters:
  ImageUri:
    Type: String
  ModelDataUrl:
    Type: String
Resources:
  Model:
    Type: AWS::SageMaker::Model
    Properties:  # no ModelName: CloudFormation generates one, so replacements work
      ExecutionRoleArn: !ImportValue ml-shared-SageMakerRoleArn
      PrimaryContainer:
        Image: !Ref ImageUri
        ModelDataUrl: !Ref ModelDataUrl
  EndpointConfig:
    Type: AWS::SageMaker::EndpointConfig
    Properties:
      KmsKeyId: !ImportValue ml-shared-KmsKeyArn
      ProductionVariants:
        - VariantName: AllTraffic
          ModelName: !GetAtt Model.ModelName
          InstanceType: ml.c6i.large
          InitialInstanceCount: 2
          InitialVariantWeight: 1.0
  Endpoint:
    Type: AWS::SageMaker::Endpoint
    Properties:
      EndpointConfigName: !GetAtt EndpointConfig.EndpointConfigName
      DeploymentConfig:
        BlueGreenUpdatePolicy:
          TrafficRoutingConfiguration:
            Type: CANARY
            CanarySize: {Type: CAPACITY_PERCENT, Value: 10}
            WaitIntervalInSeconds: 600
          TerminationWaitInSeconds: 300
        AutoRollbackConfiguration:
          Alarms:
            - AlarmName: !Ref ErrorRateAlarm
```

A new `ModelDataUrl` replaces the model, which replaces the endpoint configuration, which updates
the endpoint with a canary: 10% of capacity first, then the rest after ten minutes unless the
alarm fires. Auto scaling is two more resources, `AWS::ApplicationAutoScaling::ScalableTarget`
and `ScalingPolicy`, that depend on the endpoint.

```question
id: pv-q-custom-names
prompt: A stack update that changes a model's image fails with an error that the resource already exists. The template sets ModelName to churn-model. Why?
choices:
  - text: Changing the image requires replacing the model, and CloudFormation creates the replacement before deleting the old one, so the fixed name collides
    correct: true
  - text: Models can't be updated by CloudFormation at all
  - text: The image is in the wrong Region
  - text: The stack needs termination protection
explanation: Let CloudFormation generate names for resources that are replaced on update, or include a version in the name.
```

The same endpoint with the CDK in Python, using the low-level (L1) constructs that map one to
one to CloudFormation:

```python
from aws_cdk import Stack, aws_sagemaker as sagemaker


class EndpointStack(Stack):
    def __init__(self, scope, construct_id, *, image_uri, model_data_url, role_arn, **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        model = sagemaker.CfnModel(
            self, "Model",
            execution_role_arn=role_arn,
            primary_container=sagemaker.CfnModel.ContainerDefinitionProperty(
                image=image_uri, model_data_url=model_data_url),
        )
        config = sagemaker.CfnEndpointConfig(
            self, "Config",
            production_variants=[sagemaker.CfnEndpointConfig.ProductionVariantProperty(
                variant_name="AllTraffic", model_name=model.attr_model_name,
                instance_type="ml.c6i.large", initial_instance_count=2, initial_variant_weight=1.0)],
        )
        sagemaker.CfnEndpoint(self, "Endpoint", endpoint_config_name=config.attr_endpoint_config_name)
```

## Sharing values and accounts

- **Outputs with `Export`** and **`Fn::ImportValue`** connect stacks. CloudFormation refuses to
  delete or change an export while another stack imports it.
- **Nested stacks** reuse a template inside one deployment.
- **Dynamic references** read values at deploy time: `{{resolve:ssm:/ml/bucket}}` from Parameter
  Store and `{{resolve:secretsmanager:...}}` for secrets, so no secret is written in a template.
- **StackSets** deploy one template to many accounts and Regions. With service-managed
  permissions in AWS Organizations, new accounts in the target OUs get the stack automatically.
- **AWS Service Catalog** publishes approved products. A **launch constraint** provisions them
  with a role the user doesn't hold, and template constraints limit choices such as instance
  types. SageMaker AI Projects use the same idea for MLOps templates (repositories, pipelines,
  deployment stages) that teams launch on demand.

## Changing stacks safely

| Practice | What it prevents |
|---|---|
| **Change sets** | Surprises: they list every add, modify and replace before you execute |
| `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` | Losing training data or KMS keys when a stack is deleted or a resource replaced |
| **Stack policies** and termination protection | Accidental updates or deletion of critical resources |
| **Drift detection** | Console edits that the template doesn't know about |
| Rollback triggers | Keeping a stack update that sets off alarms during the monitoring period |
| Linting and policy checks (cfn-lint, CloudFormation Guard) in CI | Unencrypted buckets, wildcard IAM policies and similar mistakes before deployment |

```question
id: pv-q-retain-data
prompt: Developers often delete and recreate a development stack. The stack's training-data bucket and KMS key must survive deletion. What should the template use?
choices:
  - text: DeletionPolicy Retain (and UpdateReplacePolicy Retain) on the bucket and the key
    correct: true
  - text: A stack policy
    why: Stack policies control updates, not what happens when the stack is deleted.
  - text: Drift detection
  - text: A change set
explanation: Retain policies leave the resources in place when CloudFormation would otherwise delete them.
```

```card
id: pv-c-cfn-replacement
front: What happens in CloudFormation when a SageMaker AI model's image or artifact changes?
back: The model is replaced, which replaces the endpoint configuration that references it, and the endpoint is updated to the new configuration (blue/green, or canary or linear with a DeploymentConfig). Fixed custom names block the replacement.
```

```card
id: pv-c-multi-account-iac
front: StackSets or Service Catalog?
back: StackSets push the same stack to many accounts and Regions (with auto-deployment to new accounts in an OU). Service Catalog lets users launch approved templates themselves, provisioned through a launch constraint role.
```

```reflect
prompt: "Your ML platform has a shared baseline (KMS key, buckets, roles) in every account and one endpoint per model in each of dev, test and prod. How would you organize the stacks and their deployment?"
answer: "A baseline template deployed with a service-managed StackSet to the ML organizational units, exporting the key, bucket and role ARNs (or writing them to Parameter Store), with Retain policies on data resources. One stack per model and environment imports those values and defines the model, endpoint configuration, endpoint with a canary DeploymentConfig, auto scaling and alarms. A pipeline creates change sets, runs cfn-lint and Guard rules, and deploys to dev, test and then prod after approval. Drift detection runs on a schedule."
```
