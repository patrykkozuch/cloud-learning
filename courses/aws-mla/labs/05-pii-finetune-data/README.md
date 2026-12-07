# Prepare fine-tuning data without personal data

ACME wants to fine-tune a model on Amazon Bedrock so its assistant answers like their best
support agents. The source is `support_chats.jsonl`: real conversations, full of customers'
email addresses, phone numbers and card numbers. Anything that reaches the training data can
come back out of the model, so personal data must go **before** training.

```mermaid
flowchart LR
  C[support_chats.jsonl] --> R[redact<br/>emails, phones, cards] --> T[to_record<br/>conversation schema]
  T --> S[split<br/>90 / 10]
  S --> U[(S3 train.jsonl and validation.jsonl<br/>SSE-KMS)]
```

Each output line is one record in the Bedrock conversation schema:

```json
{"schemaVersion": "bedrock-conversation-2024", "system": [{"text": "You are ACME's support assistant..."}], "messages": [{"role": "user", "content": [{"text": "Where is my order 4532...?"}]}, {"role": "assistant", "content": [{"text": "It left our warehouse yesterday..."}]}]}
```

Complete the **TODOs** in `prepare_finetune.py`:

1. **Patterns** - regular expressions for email addresses and phone numbers, which must not
   match inside longer numbers.
2. **Cards** - a 16-digit number could be a card or an order number. Card numbers pass the
   **Luhn checksum**; redact only those, so the model still learns how agents talk about orders.
3. **`to_record`** - messages must start with the user, alternate roles and end with the
   assistant: skip greetings, join consecutive turns and drop unanswered questions.
4. **`upload`** - encrypt the files with the customer managed key `alias/ml-finetune-data`.

Click **Prepare data**, then **Run checks**.

:::note What the emulator does and doesn't do
S3 and KMS behave as in AWS. The customization job itself (`CreateModelCustomizationJob`) needs
real Bedrock, so the lab stops at the data it would read. Patterns catch **structured** personal
data such as emails and card numbers; names and addresses need an ML detector. In AWS you would
add Amazon Comprehend `DetectPiiEntities` (the emulator's Comprehend doesn't detect PII) and scan
the bucket with Amazon Macie. Check the record schema and limits for your model in the Bedrock
documentation: they differ between model families.
:::

:::tip Exam angle
Redact or mask personal data **before** it reaches training data, prompts or logs; Comprehend
finds PII in text, Macie finds it in S3 buckets, Guardrails mask it at run time. Fine-tuning data
is JSONL in S3, with an optional validation file, read by the job's service role, which also
needs `kms:Decrypt` on the key.
:::

**Explore:** count how many order numbers survived in `train.jsonl`, and change one digit of a
card number in the source to see the Luhn check reject it.
