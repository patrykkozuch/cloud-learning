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

# TODO 1: write the patterns. EMAIL should match addresses such as jun81@mail.example.org and
# a.nowak+orders@example.co.uk. PHONE should match North American numbers written as
# (415) 555-0134, 415-555-0134, 415 555 0134 or +1 415.555.0134. Start PHONE with (?<!\d) and end
# it with (?!\d), so it can't match ten digits inside a longer number such as an order number.
EMAIL = re.compile(r"(?!)")  # (?!) never matches: replace it
PHONE = re.compile(r"(?!)")  # (?!) never matches: replace it
CARD_CANDIDATE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def luhn_valid(number: str) -> bool:
    """The Luhn checksum that every payment card number passes."""
    # TODO 2a: keep only the digits (ignore spaces and dashes); a card has 13 to 19 of them.
    # Starting from the rightmost digit, double every second digit (the 2nd, 4th, ... from the
    # right) and subtract 9 from any result above 9. The number is valid if the sum of all the
    # digits is a multiple of 10. 4111 1111 1111 1111 is valid; 1234 5678 1234 5678 is not.
    return False


def redact(text: str) -> str:
    """Replace emails, card numbers and phone numbers with placeholders."""
    text = EMAIL.sub("[EMAIL]", text)
    # TODO 2b: CARD_CANDIDATE finds runs of 13 to 19 digits, optionally separated by spaces or
    # dashes. Replace a match with [CARD] only if luhn_valid() says it is a card number, and leave
    # order numbers alone. Hint: re.sub() accepts a function that receives each match.
    return PHONE.sub("[PHONE]", text)


def to_record(chat: dict) -> dict | None:
    """Convert a chat to a Bedrock conversation record, or None if nothing can be learned."""
    # TODO 3: the job rejects records whose messages don't start with "user", don't alternate
    # between "user" and "assistant", or don't end with "assistant". So:
    #   - skip agent turns that come before the customer's first turn (greetings),
    #   - join consecutive turns of the same role into one message, separated by "\n",
    #   - drop customer turns at the end that nobody answered,
    #   - return None if no messages remain.
    messages = [{"role": ROLES[turn["role"]], "content": [{"text": turn["text"]}]}
                for turn in chat["turns"]]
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
    # TODO 4: training data must be encrypted with the customer managed KMS key KEY_ALIAS, not
    # the default S3 key. Add ServerSideEncryption="aws:kms" and SSEKMSKeyId=KEY_ALIAS.
    s3.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/jsonl")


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
