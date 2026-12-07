"""Turn support chats into a fine-tuning dataset for Amazon Bedrock.

Redacts personal data, converts each chat to the Bedrock conversation schema, splits off a
validation set and uploads both JSON Lines files to S3, encrypted with a KMS key.
"""

import hashlib
import json
import re

import boto3

BUCKET = "ml-finetune-data"
KEY_ALIAS = "alias/ml-finetune-data"
PREFIX = "support-assistant"
SYSTEM_PROMPT = "You are ACME's support assistant. Answer briefly and politely."
ROLES = {"customer": "user", "agent": "assistant"}

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# (?<!\d) and (?!\d) stop a pattern from matching inside a longer number, such as an order number.
PHONE = re.compile(r"(?<!\d)(?:\+1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
CARD_CANDIDATE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def luhn_valid(number: str) -> bool:
    """The Luhn checksum that every payment card number passes."""
    digits = [int(ch) for ch in number if ch.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for position, digit in enumerate(reversed(digits)):
        if position % 2 == 1:  # double every second digit from the right
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def redact(text: str) -> str:
    """Replace emails, card numbers and phone numbers with placeholders."""
    text = EMAIL.sub("[EMAIL]", text)
    # Only numbers that pass the Luhn check are cards; order numbers of the same length stay.
    text = CARD_CANDIDATE.sub(lambda m: "[CARD]" if luhn_valid(m.group()) else m.group(), text)
    return PHONE.sub("[PHONE]", text)


def to_record(chat: dict) -> dict | None:
    """Convert a chat to a Bedrock conversation record, or None if nothing can be learned."""
    messages: list[dict] = []
    for turn in chat["turns"]:
        role = ROLES[turn["role"]]
        if not messages and role == "assistant":
            continue  # the record must start with the user
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"][0]["text"] += "\n" + turn["text"]  # roles must alternate
        else:
            messages.append({"role": role, "content": [{"text": turn["text"]}]})
    while messages and messages[-1]["role"] == "user":
        messages.pop()  # an unanswered question teaches nothing
    if not messages:
        return None
    return {
        "schemaVersion": "bedrock-conversation-2024",
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": messages,
    }


def redact_chat(chat: dict) -> dict:
    return {**chat, "turns": [{**turn, "text": redact(turn["text"])} for turn in chat["turns"]]}


def split(chats: list[dict], validation_percent: int = 10) -> tuple[list[dict], list[dict]]:
    train, validation = [], []
    for chat in chats:
        bucket = int(hashlib.sha256(chat["chat_id"].encode()).hexdigest(), 16) % 100
        (validation if bucket < validation_percent else train).append(chat)
    return train, validation


def to_jsonl(records: list[dict]) -> bytes:
    return "".join(json.dumps(record) + "\n" for record in records).encode()


def ensure_resources(s3, kms) -> None:
    aliases = [a["AliasName"] for a in kms.list_aliases()["Aliases"]]
    if KEY_ALIAS not in aliases:
        key = kms.create_key(Description="Fine-tuning data")["KeyMetadata"]
        kms.create_alias(AliasName=KEY_ALIAS, TargetKeyId=key["KeyId"])
    if BUCKET not in [b["Name"] for b in s3.list_buckets().get("Buckets", [])]:
        s3.create_bucket(Bucket=BUCKET)


def upload(s3, key: str, body: bytes) -> None:
    """Encrypt each object with the customer managed key, so its key policy controls access."""
    s3.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/jsonl",
                  ServerSideEncryption="aws:kms", SSEKMSKeyId=KEY_ALIAS)


def main() -> None:
    with open("support_chats.jsonl", encoding="utf-8") as f:
        chats = [json.loads(line) for line in f if line.strip()]
    train, validation = split(chats)
    files = {}
    for name, part in (("train", train), ("validation", validation)):
        records = [r for r in (to_record(redact_chat(chat)) for chat in part) if r is not None]
        files[name] = records

    s3, kms = boto3.client("s3"), boto3.client("kms")
    ensure_resources(s3, kms)
    for name, records in files.items():
        upload(s3, f"{PREFIX}/{name}.jsonl", to_jsonl(records))
        print(f"{name}: {len(records)} records -> s3://{BUCKET}/{PREFIX}/{name}.jsonl")
    print(f"Dropped {len(chats) - sum(len(r) for r in files.values())} chats without a usable exchange")


if __name__ == "__main__":
    main()
