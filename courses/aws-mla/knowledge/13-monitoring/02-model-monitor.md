---
title: Monitoring endpoints with Model Monitor and its alternatives
minutes: 25
objectives:
  - Configure data capture for endpoints and batch transform jobs
  - Explain Model Monitor baselines, schedules, monitor types and violation reports
  - Build equivalent monitoring with open-source libraries and CloudWatch for new projects
  - Connect monitoring results to alarms, dashboards and retraining
key_points:
  - "Data capture writes sampled requests and responses to S3 as JSON Lines for real-time endpoints and batch transform jobs"
  - "Model Monitor runs scheduled jobs against a baseline: data quality, model quality (with ground truth), bias drift and feature attribution drift"
  - "Results land as violation reports in S3 and as CloudWatch metrics; alarms turn them into notifications or retraining"
  - "Model Monitor stopped accepting new customers on 30 July 2026; AWS points new projects to open-source monitoring (for example with Evidently) and CloudWatch custom metrics with anomaly detection"
  - "Model quality needs predictions joined with ground truth by inference ID, so send an ID with every request"
pretest: [mn-data-capture, mn-monitor-types]
labs: [drift-retraining]
---

:::warning Availability in 2026
SageMaker Model Monitor (and Clarify, on which bias and attribution monitoring are built)
stopped accepting new customers on 30 July 2026. Existing customers keep using them, and the
exam guide still lists them, so this lesson teaches how they work. For new projects, AWS
recommends building the same checks from endpoint data capture, open-source libraries and
CloudWatch, as shown at the end of this lesson and in the lab.
:::

## Data capture

Everything starts with recording what the model saw and said:

```python
sm.create_endpoint_config(
    EndpointConfigName="churn-v9",
    ProductionVariants=[...],
    DataCaptureConfig={
        "EnableCapture": True,
        "InitialSamplingPercentage": 20,
        "DestinationS3Uri": "s3://ml-monitoring/churn/capture",
        "KmsKeyId": kms_key_arn,
        "CaptureOptions": [{"CaptureMode": "Input"}, {"CaptureMode": "Output"}],
        "CaptureContentTypeHeader": {"CsvContentTypes": ["text/csv"]},
    },
)
```

- Captured records are JSON Lines, partitioned by endpoint, variant and hour, with metadata such
  as the event ID, the **inference ID** and the time.
- Clients can pass an `InferenceId` with each request, which is how ground truth is joined to
  predictions later.
- Batch transform jobs accept a data capture configuration too. Serverless endpoints don't
  support data capture.
- Captured data can contain personal information: encrypt it, restrict access and set a
  lifecycle rule to delete it when it is no longer needed.

## How Model Monitor works

```mermaid
flowchart LR
  TR[(Training data)] --> BJ[Baselining job]
  BJ --> ST[(statistics.json<br/>constraints.json)]
  CAP[(Captured data)] --> MJ[Scheduled<br/>monitoring job]
  ST --> MJ
  GT[(Ground truth<br/>labels)] -. model quality .-> MJ
  MJ --> VR[(Violations report)]
  MJ --> CW[CloudWatch metrics]
  CW --> AL[Alarms and<br/>EventBridge]
```

| Monitor | Checks | Needs |
|---|---|---|
| **Data quality** | Missing values, data types, value ranges and distribution drift per feature | Captured inputs and a baseline from training data |
| **Model quality** | Accuracy, precision, recall, F1, AUC, RMSE and similar | Captured predictions plus ground truth labels in S3 with matching inference IDs |
| **Bias drift** | Post-training bias metrics, such as DPPL, over time | A Clarify configuration with the facet and label |
| **Feature attribution drift** | Changes in SHAP-based feature importance, compared as rankings | A Clarify SHAP baseline |

1. A **baselining job** profiles the training data and suggests constraints (types,
   completeness, ranges). Review and edit them: suggestions are a starting point.
2. A **monitoring schedule** (hourly or daily) runs a processing job over the latest captured
   window. Preprocessing scripts can flatten nested JSON requests first.
3. Each run ends as Completed, CompletedWithViolations or Failed, writes a **violations report**
   to S3, and can publish per-feature **CloudWatch metrics**.
4. Alarms on those metrics notify the team or start a retraining workflow.

```question
id: mn-q-inference-id
prompt: A model quality monitoring schedule produces no metrics, although ground truth labels are uploaded to S3 daily. Requests to the endpoint don't include any identifier. What is missing?
choices:
  - text: An inference ID sent with each request (and stored with each label), so captured predictions and labels can be joined
    correct: true
  - text: A larger sampling percentage
    why: More captured records still can't be matched to labels.
  - text: A bias drift monitor
  - text: A shorter schedule
explanation: Model quality monitoring merges predictions and labels by inference ID; without IDs there is nothing to compare.
```

```question
id: mn-q-constraints
prompt: A data quality monitor reports completeness violations every hour for an optional "promo_code" field that is legitimately empty for about 60% of requests. What should the team do?
choices:
  - text: Edit the baseline constraints for that field to reflect the expected completeness, keeping monitoring on for other checks
    correct: true
  - text: Delete the monitoring schedule
    why: That removes all checks, not only the noisy one.
  - text: Fill the field with random values in the client
  - text: Ignore the alerts
    why: Ignored alerts train people to ignore real ones.
explanation: Suggested constraints come from training data; tune them to what normal looks like so violations stay meaningful.
```

## The same checks without Model Monitor

New projects build monitoring from the same parts:

| Model Monitor piece | Alternative |
|---|---|
| Data capture | Unchanged: endpoint and batch transform data capture |
| Baselining and data quality checks | A scheduled processing job, Glue job or Lambda function using an open-source library such as Evidently (drift presets pick KS, PSI, Wasserstein or chi-square by column type) or your own statistics |
| Model quality | Join captured predictions with labels (Athena or pandas) and compute metrics |
| Bias and attribution drift | Bias metrics with pandas or scikit-learn; feature importance with the SHAP library |
| CloudWatch metrics and alarms | `put_metric_data` per feature, alarms with static thresholds or **anomaly detection** bands |
| Reports and dashboards | JSON reports in S3, CloudWatch dashboards or Amazon QuickSight |

```python
cloudwatch = boto3.client("cloudwatch")
cloudwatch.put_metric_data(
    Namespace="ML/Drift",
    MetricData=[
        {
            "MetricName": "PSI",
            "Dimensions": [{"Name": "Model", "Value": "churn"}, {"Name": "Feature", "Value": feature}],
            "Value": value,
        }
        for feature, value in psi_by_feature.items()
    ],
)
```

:::note In the lab
The drift lab computes PSI per feature from captured-style records, writes a violations report,
publishes CloudWatch metrics with an alarm, and routes a drift event through an EventBridge rule
with a numeric filter, all against the local emulator.
:::

```card
id: mn-c-monitor-types
front: What do Model Monitor's four monitor types check?
back: Data quality - types, completeness, ranges and drift of inputs. Model quality - accuracy-style metrics using ground truth joined by inference ID. Bias drift - post-training bias metrics over time. Feature attribution drift - changes in SHAP feature importance rankings.
```

```card
id: mn-c-monitor-alternatives
front: How do new projects monitor SageMaker AI endpoints now that Model Monitor is closed to new customers?
back: Keep endpoint data capture, run scheduled jobs with open-source drift libraries (such as Evidently) or custom statistics, compute quality with joined labels, publish CloudWatch custom metrics, and alarm with thresholds or anomaly detection.
```

```reflect
prompt: "Design monitoring for a new churn endpoint in an account that can't use Model Monitor. Labels arrive 30 days after each prediction."
answer: "Enable data capture at 20-50% sampling with KMS encryption and an S3 lifecycle rule; clients send an inference ID. A daily scheduled job compares the last day's inputs with the training baseline (PSI or Evidently presets per feature), checks data quality rules, and publishes per-feature drift and the mean churn score to CloudWatch, with alarms on thresholds and an anomaly band for the score. Monthly, a job joins captured predictions with labels in Athena and publishes AUC and recall, alarming on drops. Alarms notify the team and emit EventBridge events that can start a gated retraining workflow."
```
