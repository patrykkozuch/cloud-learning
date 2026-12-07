# Track and cap generative AI usage and cost

The ACME support assistant answers router questions for customers of three internet providers
(the tenants). Before it goes to production, finance wants to know what it costs per provider,
and the team wants to hear about runaway spend before the invoice arrives. You put the
assistant's model calls on a tagged **application inference profile**, cut the cost of every
call, make the client survive throttling, and measure usage from the responses and from the
model invocation logs.

```mermaid
flowchart LR
  A[assistant.py<br/>Converse with retries] --> P[Application inference profile<br/>support-assistant<br/>tags: team, app]
  P --> M[Amazon Nova Lite<br/>us-east-1, us-east-2, us-west-2]
  A --> CW[CloudWatch<br/>GenAI/Usage metrics] --> AL[Alarm: more than $5 an hour]
  P -. cost allocation tag .-> B[Budget: $300 a month<br/>80% actual, 100% forecast]
  AL --> SNS[SNS: genai-cost-alerts]
  B --> SNS
  L[(Invocation logs<br/>requestMetadata.tenant)] --> R[tenant_report.py<br/>cost per tenant]
```

Complete the **TODOs**:

1. **`main.tf`, the profile**: copy the AWS-managed US cross-Region profile instead of one
   Region's model, and add the `team` and `app` tags.
2. **`main.tf`, the budget**: count only spend tagged `app = support-assistant`, and warn at
   80% of the actual spend and when the forecast passes the limit.
3. **`build_request`** in `assistant.py`: call the profile, move the handbook (well over 1,000
   tokens) into the system prompt with a **cache point** after it, cap the answer at 400 tokens,
   and send the tenant as **request metadata**.
4. **`converse_with_retries`**: retry throttling and transient server errors with capped
   exponential backoff and full jitter; raise validation and permission errors at once.
5. **`request_cost`**: with prompt caching, `inputTokens` counts only the uncached input, so add
   cache reads and writes at their own rates (`rates.json` holds the lesson's hypothetical
   prices).
6. **`tenant_costs`** in `tenant_report.py`: calls, tokens and cost per tenant from
   `invocation-logs.jsonl`, a day of the account's invocation log records.

Click **Init** and **Apply**, then **Answer tickets** and **Tenant report**. In the report, look at
who costs the most per call and at the line about calls that skipped the profile.

:::note What the emulator does and doesn't do
The emulator's Bedrock accepts the same requests, including calls through the application
inference profile, cache points and request metadata, but every answer is a fixed stub with
the same small token counts and no cache hits, and nothing is ever throttled. That's why the tenant report reads
sample invocation logs: the emulator doesn't support invocation logging, so
`invocation-logs.jsonl` holds one day of records reduced to the fields the report needs. Real
records also carry the request and response bodies and, when caching applies, cache token
counts. Budgets stores your budget and its notifications, but no spend flows into it, and
activating `app` as a cost allocation tag happens in the Billing console, which the emulator
doesn't have.
:::

:::tip Exam angle
Application inference profiles carry cost allocation tags, so Cost Explorer and Budgets can
attribute model spend to an application; geographic and global cross-Region profiles add
throughput. Request metadata attributes usage per tenant or feature in the invocation logs, not
on the bill. Prompt caching cuts the cost of a long, repeated prefix (Nova needs at least 1,000
tokens before a cache point); `maxTokens` caps the most expensive tokens. Throttling calls for
backoff with jitter, cross-Region profiles or a quota increase, and Provisioned Throughput when
the capacity must be guaranteed. Budgets alert on ACTUAL and FORECASTED spend.
:::

**Explore:** with `request_cost`, compare one ticket with a cache hit on the handbook (say 1,300
cached tokens and 40 uncached) and one that writes the cache. If the cache expires after five idle
minutes and tickets arrive every ten minutes, every ticket pays the write rate: is caching still
worth it? Then remove the `cost_filter` from the budget, apply, and think about whose spend the
assistant's budget would now count.
