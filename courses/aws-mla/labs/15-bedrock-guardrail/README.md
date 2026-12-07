# Guard a support assistant with Bedrock Guardrails

The ACME router assistant is about to go public on the website. It answers from handbook
passages that a search step has already retrieved. Before launch, security wants it to resist
prompt attacks, keep customers' personal data out of prompts and answers, refuse legal advice,
and stop answers that the handbook doesn't support. Those rules live in an **Amazon Bedrock
guardrail**; your job is to configure it, release it, make it mandatory and use it correctly.

```mermaid
flowchart LR
  Q[Customer question] --> A[assistant.py<br/>Converse]
  P[Handbook passages] --> A
  A -->|guardrailConfig: version N| G1[Input checks<br/>prompt attack, topics, PII]
  G1 -->|blocked| B[Blocked message]
  G1 --> M[Nova Lite]
  M --> G2[Output checks<br/>PII, grounding, relevance]
  G2 --> R[Answer, masked answer<br/>or blocked message]
  IAM[IAM: support-assistant role] -.only with version N.-> M
  R --> S[summarize: outcome, stage, policies] --> L[(guardrail-log.jsonl)]
```

The starter already has content filters at HIGH, a denied topic for legal advice, a profanity
list and the Standard tier. Complete the **TODOs**:

1. **`main.tf`, prompt attacks**: add the prompt attack filter for user input.
2. **`main.tf`, sensitive information**: mask email addresses, phone numbers and ACME account
   numbers (`AC-` followed by eight digits, in a regex named `account-number`), and block
   payment card numbers.
3. **`main.tf`, grounding**: block answers with a grounding score below 0.75 or a relevance score
   below 0.5.
4. **`main.tf`, release and enforce**: publish a version of the guardrail that Terraform
   republishes whenever the guardrail changes. Then rewrite the role's policy: the assistant may
   call only Amazon Nova Lite (through the US inference profile, and the foundation model in each
   US Region), only when `bedrock:GuardrailIdentifier` is the version's ARN
   (`<guardrail ARN>:<version>`), with an explicit deny for every other value, and it may apply
   only this guardrail (on the guardrail and on its guardrail profile in each US Region).
5. **`build_request`** in `assistant.py`: send the guardrail version with the trace enabled.
   Give each passage its own `guardContent` block qualified `grounding_source`, and the
   question a block qualified both `query` and `guard_content`. Text qualified only as `query`
   or `grounding_source` feeds the grounding check and is skipped by every other policy, so a
   prompt attack hidden in a question marked only as the query would get through. Keep the
   system prompt unguarded, so that your own instructions don't trip the prompt attack filter.
6. **`summarize`**: turn one response into `outcome`, `stage` and `policies`, as the docstring
   describes. Masking sets `stopReason` to `guardrail_intervened` just as blocking does; only
   the trace tells them apart. The trace also holds the original values (`match`,
   `modelOutput`), so they must never reach the summary.

A response with the trace enabled looks like this (shortened):

```json
{
  "stopReason": "guardrail_intervened",
  "output": {"message": {"content": [{"text": "... reach them at {EMAIL}."}]}},
  "trace": {"guardrail": {
    "modelOutput": ["... reach them at sam.rivera@acme.example."],
    "inputAssessment": {"k3x9q2m7v1ab": {"invocationMetrics": {}}},
    "outputAssessments": {"k3x9q2m7v1ab": [{
      "sensitiveInformationPolicy": {"piiEntities": [
        {"match": "sam.rivera@acme.example", "type": "EMAIL", "action": "ANONYMIZED", "detected": true}
      ], "regexes": []}
    }]}
  }}
}
```

Click **Init** and **Apply**, then **Ask the assistant** and **Review sample responses**.
`sample-responses.jsonl` holds nine responses in the format that Amazon Bedrock returns: a normal
answer, prompt attacks, legal questions, card numbers, masked data and an ungrounded answer.

:::note What the emulator does and doesn't do
The emulator stores the guardrail, its policies and its versions, and its IAM policy simulator
evaluates the `bedrock:GuardrailIdentifier` condition. It doesn't evaluate text: Converse ignores
the guardrail and returns a stub answer, and `ApplyGuardrail` isn't available. That's why the
checks validate your request against the Converse API definition and test `summarize()` on the
sample responses, which were written for this lab in the documented format rather than recorded
from AWS. In AWS, try the guardrail in the console's test window or with `ApplyGuardrail` before
you release a version.
:::

:::tip Exam angle
Guardrails combine content filters (with the prompt attack filter on input), denied topics,
word filters, sensitive information filters (block, mask or detect, plus your own regexes),
contextual grounding and Automated Reasoning checks. Applications use an immutable **version**;
the draft is for editing. The `bedrock:GuardrailIdentifier` condition key enforces a guardrail
in IAM, and an explicit deny stops other policies from opening a way around it. With Converse,
once any `guardContent` block is present, only guarded content is evaluated, and tool results
are never evaluated: screen them with `ApplyGuardrail`. Traces and invocation logs contain the
original values, so protect them (for example with CloudWatch Logs data protection).
:::

**Explore:** in `review.py`'s output, count how many blocks came from the input checks; those
cost no model tokens. Then think about the support phone number in the handbook: an answer that
quotes it would have the number masked. How would you allow it while still masking customers'
numbers? (One approach is to set the PHONE entity to mask only input, with `input_action` and
`output_action`.)
