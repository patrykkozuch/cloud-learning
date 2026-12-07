---
title: CI/CD for ML with the AWS developer tools
minutes: 25
objectives:
  - Map ML release artifacts (code, containers, pipelines, models, infrastructure) to CI/CD stages
  - Build pipelines with CodePipeline, CodeBuild, CodeDeploy, CodeCommit, CodeConnections and CodeArtifact
  - Add automated tests, approvals and cross-account promotion
  - Trigger retraining and redeployment from code, data and monitoring events
key_points:
  - "Two loops: a build pipeline that trains and registers models, and a deployment pipeline that promotes approved versions through staging to production"
  - "CodePipeline runs stages; CodeBuild tests and builds; CodeDeploy shifts traffic for Lambda and ECS; CodeCommit or a Git provider through CodeConnections holds code; CodeArtifact holds packages"
  - "ML tests add data validation, quality gates against production, integration tests on a staging endpoint and load tests"
  - "Manual approval actions and Model Registry approvals record who released what"
  - "Cross-account promotion needs resource policies on the registry, bucket and repository, KMS key policies, and deployment roles in the target accounts"
pretest: [mo-codeconnections, mo-ml-tests]
labs: [stacks-quality-gate]
---

Software CI/CD releases one artifact: code. ML releases several, and they change for different
reasons.

| Artifact | Changes when | Path to production |
|---|---|---|
| Feature and training code | A developer commits | Tests, then a SageMaker pipeline run |
| Container images | Dependencies or the Dockerfile change | Build, scan, push to ECR |
| Model versions | Retraining on a schedule, new data or drift | Quality gate, registry approval, deployment pipeline |
| Infrastructure (endpoints, alarms, roles) | An IaC change | Change set, then stack deployment per environment |
| Prompts and agent configurations | A prompt or tool change | Evaluation gate (lesson 5) |

## Two pipelines

The pattern used by SageMaker AI project templates separates **building** a model from
**deploying** it, connected by the Model Registry:

```mermaid
flowchart LR
  subgraph Build[Model build pipeline]
    S1[Source<br/>CodeCommit or GitHub] --> B1[CodeBuild<br/>tests, update pipeline] --> SP[SageMaker pipeline run] --> REG[(Model Registry<br/>pending approval)]
  end
  subgraph Deploy[Model deployment pipeline]
    APP[Approval event] --> STG[Deploy to staging] --> TEST[Integration and<br/>load tests] --> MA[Manual approval] --> PRD[Deploy to production<br/>with canary]
  end
  REG --> APP
```

| Service | Role in ML CI/CD |
|---|---|
| **AWS CodeCommit** | Managed Git repositories; open to new customers again since November 2025 |
| **AWS CodeConnections** | Connects pipelines to GitHub, GitLab and Bitbucket (formerly CodeStar Connections) |
| **AWS CodePipeline** | Stages and actions; V2 pipelines add triggers filtered by branch, tag or file path, variables, and rollback of failed stages |
| **AWS CodeBuild** | Runs tests, linting and image builds from a buildspec; publishes test reports |
| **AWS CodeDeploy** | Canary or linear traffic shifting with alarm rollback for Lambda, ECS and EC2 (SageMaker AI endpoints use their own deployment guardrails) |
| **AWS CodeArtifact** | Private Python and other package repositories |
| **Amazon ECR** with Amazon Inspector | Image storage and vulnerability scanning |
| **AWS CloudFormation** | Deploys the endpoint stack in each environment |

A build stage in CodeBuild might lint, run unit tests and then update and run the training
pipeline:

```yaml
version: 0.2
phases:
  install:
    runtime-versions:
      python: 3.12
    commands:
      - pip install -r requirements-dev.txt
  pre_build:
    commands:
      - ruff check src tests
      - pytest tests/unit --junitxml=reports/unit.xml
  build:
    commands:
      - python pipelines/run_pipeline.py --name churn-training --wait
reports:
  unit-tests:
    files:
      - unit.xml
    base-directory: reports
    file-format: JUNITXML
```

## Testing ML systems

| Test | Catches | Where it runs |
|---|---|---|
| Unit tests of feature code | Logic bugs in transformations | CodeBuild |
| Data validation (schema, completeness, ranges) | Broken upstream data | First processing step of the pipeline |
| Quality gate against a threshold and the production model | Model regressions | Pipeline condition step |
| Bias checks on the candidate | Fairness regressions | Pipeline processing step |
| Integration tests against a staging endpoint | Serialization, input format and container errors | Deployment pipeline, staging stage |
| Load tests at the expected request rate | Latency and capacity problems | Staging stage |
| Image, dependency and template scans | Vulnerabilities and misconfigurations | Build stage |
| Smoke tests and alarms after release | Broken production releases | Canary deployment with rollback |

```question
id: mo-q-integration-test
prompt: A new model version passed offline evaluation, but after release the endpoint returned errors because the inference script expected a different JSON field name than the client sends. Which test should the deployment pipeline add?
choices:
  - text: Integration tests that invoke the staging endpoint with real sample requests in the production format
    correct: true
  - text: A higher AUC threshold
    why: Model quality doesn't test the serving contract.
  - text: More training epochs
  - text: A larger instance type
explanation: Offline evaluation tests the model; integration tests test the deployed container and its interface with clients.
```

## Promotion across accounts

Most organizations keep tooling, staging and production in separate AWS accounts. The pipeline
in the tooling account assumes **deployment roles** in the target accounts. Those accounts need
read access to what they deploy: a resource policy on the **model package group**, the artifact
**bucket policy**, the **ECR repository policy**, and a **KMS key policy** that lets their roles
decrypt the artifacts. A **manual approval action** before production records who approved the
release.

## Triggers

| Trigger | Starts |
|---|---|
| Commit to the main branch | Build pipeline |
| New data in S3 or a schedule | SageMaker pipeline (retraining) |
| Drift or quality alarm | Investigation, and retraining if new data exists (module 13) |
| Model approval | Deployment pipeline |

```question
id: mo-q-retrain-loop
prompt: A drift alarm starts retraining automatically. Last week an upstream system began sending a feature in the wrong unit, and the pipeline retrained every hour on broken data. What should the design include?
choices:
  - text: Data validation that fails the pipeline and alerts people when inputs break expectations, plus a minimum interval and a requirement for new labeled data before retraining
    correct: true
  - text: Retraining every 10 minutes instead
    why: Retraining faster on broken data produces more broken models.
  - text: Removing the quality gate so retraining finishes faster
  - text: Disabling the drift alarm
    why: Drift detection is useful; it needs guarding, not removal.
explanation: Drift caused by broken data needs a fix upstream, not a new model; retraining triggers need validation, limits and gates.
```

```card
id: mo-c-dev-tools
front: What does each AWS developer tool do in ML CI/CD?
back: CodeCommit (Git repositories) or CodeConnections (GitHub, GitLab, Bitbucket) for source; CodePipeline for stages, approvals and triggers; CodeBuild for tests, linting and image builds; CodeDeploy for canary or linear Lambda and ECS releases; CodeArtifact for private packages.
```

```card
id: mo-c-two-pipelines
front: How are model building and model deployment separated in MLOps?
back: A build pipeline tests code, runs the SageMaker pipeline and registers candidates as pending approval. An approval event starts a deployment pipeline that deploys to staging, runs integration and load tests, waits for manual approval and deploys to production with a canary.
```

```reflect
prompt: "Your team's model code is in GitHub, models are trained in a tooling account and served in a production account. List the CI/CD components and permissions you would set up."
answer: "A CodeConnections connection to GitHub; a CodePipeline V2 build pipeline triggered by the main branch with CodeBuild for linting, unit tests and running the SageMaker pipeline; a model package group with a resource policy for the production account; a deployment pipeline started by the approval event, deploying a CloudFormation stack to staging, running integration and load tests in CodeBuild, then a manual approval and a production deployment with a canary DeploymentConfig. Permissions: deployment roles in each target account trusted by the tooling account, bucket, ECR and KMS key policies granting read and decrypt to those roles, and CloudTrail to record releases."
```
