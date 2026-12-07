---
title: Choosing between commonly confused services
minutes: 30
objectives:
  - Choose ingestion, transformation, storage and vector services from data requirements
  - Choose the modeling approach, training setup and evaluation tools for a use case
  - Choose hosting, orchestration and CI/CD options for deployment requirements
  - Choose monitoring, cost and security services for operational requirements
key_points:
  - "Kinesis Data Streams for replayable streams with custom consumers; Data Firehose to deliver and convert into S3 and other stores; Managed Service for Apache Flink for windows and state"
  - "Climb the customization ladder only as needed - AI service, prompt, RAG, fine-tuning, distillation or training your own model"
  - "Real-time for steady low latency, serverless for intermittent, asynchronous for large or slow, batch transform for whole datasets; multi-model endpoints and inference components share instances"
  - "SageMaker Pipelines for ML steps with lineage and registry, Step Functions for cross-service workflows and approvals, MWAA for existing Airflow, EventBridge for triggers"
  - "CloudWatch watches, CloudTrail audits, Config checks configuration, Inspector scans, Macie finds PII, Guardrails filter generative AI"
pretest: [ex-firehose-parquet, ex-retraining-pipeline]
---

Many exam questions come down to choosing between two services that both sound right. These
tables summarize the distinctions taught throughout the course.

## Data preparation

| Requirement | Choose | Rather than |
|---|---|---|
| Streaming data with replay, ordering per shard and several custom consumers | **Kinesis Data Streams** | Firehose, which delivers but doesn't let consumers replay |
| Deliver streaming data to S3, Redshift or OpenSearch, converting JSON to Parquet | **Amazon Data Firehose** | Custom consumers |
| Windowed aggregates and stateful stream processing | **Managed Service for Apache Flink** | Kinesis Data Analytics for SQL (discontinued) |
| Serverless Spark ETL with the Data Catalog | **AWS Glue** | EMR, when you need cluster control or other big data frameworks |
| Visual data preparation without code | **SageMaker Canvas** (Data Wrangler) or **Glue DataBrew** | Writing Spark |
| Ad hoc SQL over S3 | **Athena** | Loading everything into a warehouse |
| Reusable features, online and offline, point in time | **SageMaker Feature Store** | Ad hoc feature tables |
| Data quality rules in pipelines | **Glue Data Quality** | Manual checks |
| Find PII in S3 objects; in text | **Macie**; **Comprehend** (PII detection) | Inspector, which scans software |
| Move files from on premises; hybrid file access; private network link | **DataSync**; **Storage Gateway**; **Direct Connect** | Scripts |
| Vectors with rich search and low latency | **OpenSearch** (Serverless or managed) | |
| Vectors next to relational data | **Aurora PostgreSQL with pgvector** | A second system to synchronize |
| Very large, rarely queried vector sets at low cost | **S3 Vectors** | Always-on clusters |
| RAG without operating a vector store | **Managed Bedrock knowledge base** | |

```question
id: ex-q-streams-vs-firehose
domain: data
prompt: A fraud team wants three applications to read the same transaction stream independently, each at its own pace, and to reprocess the last 24 hours after a bug fix. Which service fits?
choices:
  - text: Amazon Kinesis Data Streams with a retention period of at least 24 hours
    correct: true
  - text: Amazon Data Firehose
    why: Firehose delivers to destinations; consumers can't read or replay it.
  - text: Amazon SQS standard queue
    why: Messages are deleted when consumed, so three independent readers and replay don't fit.
  - text: AWS DataSync
explanation: Data Streams keeps records for the retention period, and each consumer tracks its own position, so replays and multiple consumers are natural.
```

## Model development

**The customization ladder** - stop at the first step that meets the requirement:

1. An **AI service** (Textract, Transcribe, Translate, Comprehend, Rekognition, Polly, Lex,
   Personalize) when the task is standard.
2. A **foundation model with prompt engineering** in Bedrock.
3. **RAG** when answers need current or private knowledge, with citations.
4. **Fine-tuning** when the model needs a style, format or task behavior that prompts can't
   achieve; **distillation** to make a large model's behavior cheaper.
5. **Training your own model** in SageMaker AI (built-in algorithms, script mode, JumpStart models)
   for tabular, forecasting or domain-specific tasks, or when you need full control.

| Requirement | Choose |
|---|---|
| Tabular model with little code | SageMaker Canvas (AutoML) |
| Gradient boosting on tabular data | Built-in XGBoost or script mode |
| Your own PyTorch or TensorFlow code | Script mode with framework containers |
| Open-weight models to fine-tune or deploy | SageMaker JumpStart |
| Hyperparameter search on a budget | Automatic model tuning with Bayesian or Hyperband and early stopping |
| Experiment tracking and comparison | Managed MLflow, then the Model Registry |
| Evaluate foundation models and RAG | Bedrock evaluations (programmatic, LLM-as-a-judge, human) and knowledge base evaluations |
| Explain predictions and measure bias | SHAP and bias metrics (Clarify for existing customers, or open-source libraries) |

## Deployment and orchestration

| Requirement | Choose |
|---|---|
| Steady traffic, low latency | Real-time endpoint with auto scaling |
| Intermittent traffic, cold starts acceptable | Serverless inference |
| Large payloads or minutes per request | Asynchronous inference |
| Score a whole dataset offline | Batch transform (Bedrock batch inference for foundation models) |
| Thousands of similar models | Multi-model endpoint |
| Several models or LLMs sharing GPUs, scaling independently | Inference components |
| Sequence of containers per request | Inference pipeline |
| Foundation model without infrastructure | Bedrock on demand; Custom Model Import for your own weights |
| Agents from any framework | AgentCore Runtime, with Gateway, Identity, Memory, Policy and Observability |
| ML workflow with lineage, caching and registry | SageMaker Pipelines |
| Workflow across many services with waits and approvals | Step Functions |
| Existing Airflow DAGs | Amazon MWAA |
| Containerized batch compute | AWS Batch |
| Schedules and event triggers | EventBridge |
| Build, test, approve, deploy | CodePipeline with CodeConnections or CodeCommit, CodeBuild, CodeDeploy, CodeArtifact |
| Infrastructure as code; self-service products | CloudFormation or CDK; Service Catalog |

```question
id: ex-q-orchestrator
domain: deploy
prompt: A nightly workflow runs a Glue ETL job, starts a SageMaker AI training job, waits for a data steward's approval through an email link, and then updates a DynamoDB table. Which orchestrator fits best?
choices:
  - text: AWS Step Functions, using service integrations and a callback task token for the approval
    correct: true
  - text: SageMaker Pipelines alone
    why: Pipelines focus on ML steps; the cross-service flow with an emailed approval fits Step Functions better.
  - text: A cron job on an EC2 instance
  - text: Amazon SQS
explanation: Step Functions coordinates many AWS services directly, waits on task tokens for human steps, and retries and catches errors.
```

## Operations and security

| Requirement | Choose |
|---|---|
| Metrics, logs, alarms, dashboards | CloudWatch (Logs Insights, anomaly detection) |
| Traces through services and agents | X-Ray, OpenTelemetry, AgentCore Observability |
| Drift and data quality in production | Endpoint data capture with Model Monitor, or PSI and Evidently checks with CloudWatch |
| Operational anomalies across an application | DevOps Guru |
| Rightsizing and idle resources | Compute Optimizer, Inference Recommender |
| Spend, forecasts and alerts | Cost Explorer, Budgets, Cost Anomaly Detection, data exports |
| Commitment discounts for SageMaker AI | SageMaker AI Savings Plans |
| Who did what | CloudTrail |
| Is the configuration compliant | AWS Config |
| Account-wide best-practice checks | Trusted Advisor |
| Vulnerabilities in images and code | Amazon Inspector (CodeGuru on older questions) |
| Sensitive data in S3 | Macie |
| Keys and secrets | KMS; Secrets Manager |
| Safe generative AI input and output | Bedrock Guardrails |

## Renamed and retired names

| You may see | What it is now |
|---|---|
| Amazon SageMaker (the ML service) | Amazon SageMaker AI |
| Kinesis Data Firehose | Amazon Data Firehose |
| Kinesis Data Analytics | Managed Service for Apache Flink (SQL applications discontinued in January 2026) |
| Amazon QuickSight | Part of AWS Quick |
| SageMaker Data Wrangler, Autopilot | Capabilities of SageMaker Canvas |
| Agents for Amazon Bedrock | Bedrock Agents Classic (maintenance); AgentCore for new agents |
| Elastic Inference, SageMaker Edge Manager | Retired in 2024 |

```card
id: ex-c-customization-ladder
front: What is the customization ladder for AI solutions?
back: AI service for standard tasks, then a foundation model with prompt engineering, then RAG for current or private knowledge, then fine-tuning for style or task behavior (distillation for cheaper copies), and finally training your own model for tabular or specialized problems. Stop at the first step that meets the requirement.
```

```card
id: ex-c-hosting-choice
front: Match the traffic pattern to the SageMaker AI hosting option.
back: Steady and latency-sensitive - real-time endpoint. Intermittent, cold starts acceptable - serverless. Large payloads or long processing - asynchronous (scales to zero). Whole datasets offline - batch transform. Many similar models - multi-model endpoint. Several models sharing GPUs - inference components.
```

```reflect
prompt: "Pick three pairs of services you still confuse (for example Glue and EMR, Step Functions and SageMaker Pipelines, Config and CloudTrail). For each pair, write one sentence that states when you would choose each."
answer: "Glue for serverless Spark ETL with the Data Catalog, EMR when you need cluster control or other frameworks. Step Functions for cross-service workflows with waits and approvals, SageMaker Pipelines for ML steps with lineage, caching and the registry. CloudTrail answers who called which API and when, Config answers what a resource's configuration is and whether it complies."
```
