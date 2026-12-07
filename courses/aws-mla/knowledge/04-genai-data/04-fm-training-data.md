---
title: Data for FM customization, safely
minutes: 30
objectives:
  - Prepare datasets for supervised fine-tuning, distillation and reinforcement fine-tuning in Amazon Bedrock, and for continued pre-training
  - Validate prompt-response pairs for structure, quality, safety and leakage
  - Detect personal data with Amazon Comprehend, Amazon Macie and AWS Glue, and mask, redact, pseudonymize or anonymize it
key_points:
  - "Fine-tuning: labeled JSONL examples (prompt-completion pairs or conversations in the model's schema); continued pre-training: unlabeled text records; distillation: prompts or invocation logs, answered by a teacher model; reinforcement fine-tuning: prompts plus a reward function"
  - "Quality beats quantity: a few hundred to a few thousand correct, varied, consistently formatted examples that look like production inputs"
  - "Validate automatically: schema, roles, token limits, duplicates, leakage of evaluation data, toxicity and PII; then spot-check with humans or an LLM judge"
  - "Redaction removes or replaces values with a type label, masking hides part of a value, pseudonymization (tokenization) is reversible with a key, anonymization is irreversible"
  - "Comprehend detects PII in text, Macie discovers it in S3 buckets, Glue and DataBrew detect and transform it in pipelines; data the model never sees can't leak"
pretest: [gd-finetune-format, gd-pii-redaction]
labs: [pii-finetune-data]
---

When prompting and retrieval are not enough, you customize a foundation model with your own
data. The model will reproduce patterns from that data, good and bad: formatting mistakes,
toxic language, and personal data. Preparing customization data is therefore as much about
**validation and protection** as about formatting.

## Which data for which customization

| Customization | Teaches the model | Data you provide | Where |
|---|---|---|---|
| **Supervised fine-tuning** | A task, a format or a style | Labeled examples: input and desired output | Bedrock customization job, or SageMaker AI |
| **Distillation** | To imitate a larger teacher model on your use case, in a smaller student | Prompts (or production invocation logs); the teacher generates the responses | Bedrock |
| **Reinforcement fine-tuning** | To prefer better answers, as judged by a reward | Prompts, plus a reward function (an AWS Lambda grader, rule-based or an LLM judge) | Bedrock, or SageMaker AI |
| **Continued pre-training** | The language and knowledge of a domain | Unlabeled domain text, usually mixed with general text | SageMaker AI (for example Amazon Nova recipes on HyperPod), or your own training code for open-weight models |

All of them use **JSON Lines** files in S3, with an optional separate **validation** file. The
exact schema depends on the model family and the recipe, so always check its documentation.
Typical shapes:

```json
{"prompt": "Classify the ticket: My card was charged twice.", "completion": "billing"}
```

```json
{"schemaVersion": "bedrock-conversation-2024",
 "system": [{"text": "Answer as ACME support, briefly."}],
 "messages": [{"role": "user", "content": [{"text": "How do I reset my router?"}]},
              {"role": "assistant", "content": [{"text": "Hold the reset button for 10 seconds, then wait for the light to turn green."}]}]}
```

```json
{"text": "SECTION 4.2 INDEMNIFICATION. The Supplier shall indemnify ..."}
```

The first is a prompt-completion pair, the second a conversation record in the Bedrock
conversation schema (shown across lines here; in the file each record is one line), the third a
continued pre-training record (raw text, one document per line; the field name depends on the
recipe).

```card
id: gd-c-customization-data
front: What data does each Bedrock customization type need?
back: "Fine-tuning: labeled input-output examples. Distillation: prompts or invocation logs (a teacher writes the answers). Reinforcement fine-tuning: prompts plus a reward function. Continued pre-training (on SageMaker AI): unlabeled domain text."
```

### What good fine-tuning data looks like

- **Representative:** inputs look like real production inputs, including messy ones.
- **Correct and consistent:** every output is the answer you want, in the format you want. Mixed
  styles teach a mixed style.
- **Varied:** covers the range of tasks, topics and edge cases, balanced so one task does not
  dominate.
- **Enough, not huge:** hundreds to a few thousand high-quality examples often beat tens of
  thousands of noisy ones.
- **Separate from evaluation:** keep a held-out test set that never enters training.

## Validating prompt-response pairs

Automate the checks that machines do well, and sample the rest for humans:

| Check | How |
|---|---|
| Structure | Each line parses as JSON; required fields exist; roles alternate user/assistant; no empty texts |
| Length | Each record fits the model's maximum sequence length in tokens; flag extreme outliers |
| Duplicates | Exact and near duplicates removed (hashing, embeddings) |
| Leakage | No overlap with the evaluation set (exact and near matches) |
| Safety | Toxicity and harmful content screened with Amazon Comprehend toxicity detection or Bedrock Guardrails (the `ApplyGuardrail` API) |
| Personal data | PII detected and removed (below) |
| Correctness | Human review of a sample (SageMaker Ground Truth or your own reviewers) or an LLM judge with a rubric |

```question
id: gd-q-validation-split
prompt: You fine-tune a model and want to detect overfitting during training. What should you provide to the Bedrock customization job?
choices:
  - text: A separate validation dataset, drawn from the same distribution but not overlapping the training data
    correct: true
  - text: The test set used for the final evaluation, as validation data
    why: Then the test set influences training decisions and stops being an unbiased final check.
  - text: A copy of the training data as validation data
    why: Validation loss on training data falls with overfitting instead of revealing it.
  - text: Nothing; Bedrock detects overfitting by itself
explanation: Bedrock reports training and validation loss. Validation loss rising while training loss falls is the classic sign of overfitting.
```

## Protecting personal data

### Finding it

- **Amazon Macie** scans S3 buckets and reports objects containing personal data (names,
  addresses, credentials, financial and health identifiers) using managed and custom data
  identifiers. Start here to know *where* sensitive data is.
- **Amazon Comprehend** detects PII entities in text (`DetectPiiEntities`,
  `ContainsPiiEntities`) and can run asynchronous jobs that write redacted copies of documents.
  **Comprehend Medical** detects protected health information.
- **AWS Glue** sensitive data detection and **Glue DataBrew** find PII in columns during ETL and
  transform it.
- **Amazon Transcribe** can redact PII in transcripts of audio.
- **Bedrock Guardrails** sensitive information filters block or mask PII at inference time: a
  second layer, not a replacement for cleaning training data.

### Treating it

| Technique | What happens to "jane.doe@example.com" | Reversible? | Use when |
|---|---|---|---|
| **Redaction** | Removed, or replaced with a type label: `[EMAIL]` | No | The value adds nothing; the model should learn the pattern, not the value |
| **Masking** | `j*******@example.com` | No | People need a hint of the value (support screens) |
| **Hashing** | `5f2b…` (salted, deterministic) | No (with a secret salt) | You must join or count by identity without seeing it |
| **Pseudonymization / tokenization** | `CUST-7731`, mapped back through a protected vault | Yes, with the key | Authorized re-identification must stay possible |
| **Generalization** | Age 34 → 30–39; full address → city | No | Analytics need the attribute at a coarser level |
| **Synthetic replacement** | A realistic fake email such as `alex.k@example.org` | No | Fine-tuning text should stay natural |
| **Anonymization** (combining the above so no one can be re-identified) | — | No | Data must fall outside personal data rules |

:::warning Pseudonymized is still personal
Tokenized or hashed data can often be linked back to a person, so laws such as the GDPR still
treat it as personal data. Only true anonymization removes that status, and it is harder than it
looks: combinations of quasi-identifiers (postal code, birth date, gender) can re-identify people.
:::

A minimal redaction step with Comprehend might look like this:

```python
comprehend = boto3.client("comprehend")

def redact(text: str) -> str:
    entities = comprehend.detect_pii_entities(Text=text, LanguageCode="en")["Entities"]
    for e in sorted(entities, key=lambda e: e["BeginOffset"], reverse=True):
        if e["Score"] >= 0.8:
            text = text[: e["BeginOffset"]] + f"[{e['Type']}]" + text[e["EndOffset"]:]
    return text
```

Replace from the end of the text backwards so earlier offsets stay valid. In the lab you build a
rule-based version of this step, because the local emulator's Comprehend does not detect PII.

```question
id: gd-q-hash-join
prompt: Analysts must count how many support tickets each customer opened, across datasets, without ever seeing customer emails. Which treatment of the email column fits?
choices:
  - text: Salted, deterministic hashing of the email, with the salt kept secret
    correct: true
  - text: Redaction to [EMAIL]
    why: Every customer would get the same value, so counting per customer becomes impossible.
  - text: Random synthetic replacement
    why: The same customer would get a different fake email in each record.
  - text: Leaving the emails in clear text but encrypting the bucket
    why: Analysts would still see the emails.
explanation: Deterministic hashing maps each email to the same opaque value everywhere, so joins and counts still work. The secret salt prevents dictionary attacks.
```

```reflect
prompt: You are given 50,000 support chat transcripts to fine-tune an assistant. List the preparation and validation steps you would run before starting the customization job, in order.
answer: "Discover sensitive data (Macie on the bucket); detect PII in the text (Comprehend or rules) and redact or replace it with placeholders or synthetic values; filter toxic or abusive content (Comprehend toxicity or Guardrails); convert each conversation to the model's JSONL schema with alternating roles; drop empty, broken, very long or duplicate records; split off a validation set and a held-out test set with no overlap; sample records for human or LLM-judge review of correctness and tone; encrypt the files with a KMS key and restrict access to the customization job's role."
```
