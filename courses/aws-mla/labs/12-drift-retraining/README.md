# Detect drift and trigger retraining

The churn model's endpoint records its traffic with **data capture**. The team's account can't
use SageMaker Model Monitor, which stopped accepting new customers on 30 July 2026, so you build
the same monitoring yourself: a daily job compares the day's captured requests with the
training baseline, writes a violations report in Model Monitor's format, and publishes metrics
and an event. CloudWatch alarms tell the team, and an EventBridge rule queues a retraining
request, but only when the data itself is valid.

```mermaid
flowchart LR
  CAP[(S3: data capture<br/>endpoint/variant/yyyy/mm/dd/hh)] --> JOB[monitor.py<br/>PSI and data quality]
  BL[(baseline.json<br/>training deciles)] --> JOB
  JOB --> REP[(constraint_violations.json)]
  JOB --> CW[CloudWatch metrics<br/>FeaturePSI, MaxPSI,<br/>DataQualityViolations]
  CW --> AL[Alarms<br/>drift on 2 of 3 days,<br/>any quality violation] --> SNS[SNS: ml-team-alerts]
  JOB --> EB{EventBridge rule<br/>max_psi above 0.2<br/>and no violations}
  EB --> Q[SQS: churn-retraining-requests]
```

The simulated traffic covers three days:

| Day | What happened | What the job should find |
|---|---|---|
| 2026-12-01 | A normal day | Every PSI below 0.1, no violations, nothing queued |
| 2026-12-02 | A student campaign starts: 40% of requests come from young, new customers | Drift in age, tenure and the predictions, and one retraining request |
| 2026-12-03 | The campaign continues, and mobile app 5.2 leaves out `tenure_months` and sends `support_calls` as text in 35% of requests | The same drift plus two data quality violations: a job for the app team, not for retraining |

Complete the **TODOs**:

1. **`bin_shares`** in `monitor.py`: the share of values in each of the baseline's bins. The
   bins come from the training deciles in `baseline.json`; a value equal to an edge belongs to
   the bin above it, and the first and last bins are open-ended.
2. **`psi`**: the population stability index from the lesson. The `support_calls` baseline has
   an empty first bin, so treat shares below `eps` as `eps`.
3. **`quality_violations`**: `completeness_check` and `data_type_check` violations, in the
   format of Model Monitor's `constraint_violations.json`.
4. **`publish`**: per-feature `FeaturePSI` metrics plus `MaxPSI` and `DataQualityViolations`
   (4a), then one **Data drift report** event (4b). PutEvents doesn't raise when an entry
   fails, so check `FailedEntryCount`.
5. **`main.tf`, the drift alarm**: alarm when `MaxPSI` is above 0.2 on 2 of the last 3 days.
6. **`main.tf`, the retraining rule**: match only reports with `max_psi` above 0.2 **and** no
   data quality violations.

Click **Init**, **Apply** and **Simulate traffic**, then run the job for each day and compare
the output with the table. **Read retraining queue** should show a single request, for
2026-12-02.

:::note What the emulator does and doesn't do
S3, CloudWatch metrics and alarms, EventBridge (including numeric matching), SQS and SNS all
run in the emulator. It can't host an endpoint, so `simulate_traffic.py` writes the records that
data capture would have written, in the same format and S3 layout. The emulator evaluates an
alarm once per period, here a day, so neither alarm changes state during the lab. In AWS, the
data quality alarm would go to ALARM after the 2026-12-03 run, and so would the drift alarm with
one run a day (2026-12-02 and 2026-12-03 are both above 0.2). Model Monitor's own
`baseline_drift_check` uses its own distance measure and `comparison_threshold` rather than PSI;
open-source libraries such as Evidently offer PSI among their drift tests.
:::

:::tip Exam angle
Data capture writes sampled requests and responses to S3 as JSON Lines, one folder per hour.
Model Monitor compares them with a baseline (`statistics.json` and `constraints.json`) and
reports `data_type_check`, `completeness_check`, `baseline_drift_check` and similar violations.
CloudWatch alarms use **M of N** datapoints (`DatapointsToAlarm` with `EvaluationPeriods`) to
ignore one-off spikes. EventBridge numeric matching only matches JSON numbers, an SQS target
needs a queue policy that lets `events.amazonaws.com` send, and a data quality failure is fixed
upstream instead of being retrained on.
:::

**Explore:** set `CAMPAIGN_SHARE` in `simulate_traffic.py` to 0.1, simulate again and rerun the
2026-12-02 job: which features still drift? Then lower `min_completeness` for `tenure_months`
in `baseline.json` to 0.6 and click **Apply**: the 2026-12-03 run now reports only the type
error. That is how a team tunes suggested constraints, and also how it can hide a real problem.
To test what an alarm does without waiting for data, run
`aws cloudwatch set-alarm-state --alarm-name churn-data-quality --state-value ALARM --state-reason test`.
