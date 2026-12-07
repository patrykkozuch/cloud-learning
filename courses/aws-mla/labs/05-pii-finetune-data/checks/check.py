"""Checks for the fine-tuning data lab.

Usage: check.py patterns|cards|records|output
"""

import importlib
import json
import os
import re
import sys
import traceback
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

BUCKET = "ml-finetune-data"
KEY_ALIAS = "alias/ml-finetune-data"
PREFIX = "support-assistant"
SCHEMA = "bedrock-conversation-2024"

step = sys.argv[1]

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\d)(?:\+1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
DIGIT_RUN = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def load():
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module("prepare_finetune")
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"prepare_finetune.py could not be imported:\n{traceback.format_exc(limit=2)}")


def call(function, *args):
    try:
        return function(*args)
    except Exception:  # noqa: BLE001
        fail(f"{function.__name__}() raised an error:\n{traceback.format_exc(limit=3)}")


def luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def leftover_pii(text: str) -> list[str]:
    found = EMAIL.findall(text) + PHONE.findall(text)
    found += [m for m in DIGIT_RUN.findall(text) if luhn(m)]
    return found


def expect_redaction(module, text: str, expected: str, todo: str) -> None:
    got = call(module.redact, text)
    expect(got == expected, f"redact({text!r})\n  returned {got!r}\n  expected {expected!r} ({todo})")


def check_patterns():
    module = load()
    cases = [
        ("My email is jun81@mail.example.org.", "My email is [EMAIL]."),
        ("Write to a.nowak+orders@example.co.uk today", "Write to [EMAIL] today"),
        ("Call me at (415) 555-0134.", "Call me at [PHONE]."),
        ("Call me at 415-555-0134 or 415 555 0134", "Call me at [PHONE] or [PHONE]"),
        ("New number: +1 206.555.0199", "New number: [PHONE]"),
        ("Order 1234567812345678 hasn't arrived", "Order 1234567812345678 hasn't arrived"),
        ("Tracking 9400111202555842332669", "Tracking 9400111202555842332669"),
    ]
    for text, expected in cases:
        expect_redaction(module, text, expected, "TODO 1")
    print("redact() replaces emails and phone numbers, and leaves longer numbers alone")


def check_cards():
    module = load()
    for number, valid in (("4111 1111 1111 1111", True), ("4111111111111111", True),
                          ("5500-0000-0000-0004", True), ("378282246310005", True),
                          ("1234 5678 1234 5678", False), ("4111111111111112", False),
                          ("411111111111", False)):
        got = call(module.luhn_valid, number)
        expect(got is valid or got == valid,
               f"luhn_valid({number!r}) returned {got!r}; expected {valid} (TODO 2a)")
    cases = [
        ("My card 4111 1111 1111 1111 was charged twice", "My card [CARD] was charged twice"),
        ("Card 5500-0000-0000-0004, email ben@example.com", "Card [CARD], email [EMAIL]"),
        ("Order 1234567812345678 for card 378282246310005", "Order 1234567812345678 for card [CARD]"),
    ]
    for text, expected in cases:
        expect_redaction(module, text, expected, "TODO 2b")
    print("luhn_valid() tells card numbers from order numbers, and redact() replaces only cards")


def text_of(message):
    return message["content"][0]["text"]


def check_records():
    module = load()
    chat = {"chat_id": "t1", "turns": [
        {"role": "agent", "text": "Hi! How can I help?"},
        {"role": "customer", "text": "Hi, quick question."},
        {"role": "customer", "text": "Where is my order?"},
        {"role": "agent", "text": "It ships today."},
        {"role": "customer", "text": "Thanks!"},
    ]}
    record = call(module.to_record, chat)
    expect(isinstance(record, dict), "to_record() should return a dict for a chat with an answer")
    expect(record.get("schemaVersion") == SCHEMA,
           f'schemaVersion should be "{SCHEMA}"; got {record.get("schemaVersion")!r}')
    system = record.get("system")
    expect(isinstance(system, list) and system and system[0].get("text"),
           'system should be a list like [{"text": "..."}]')
    messages = record.get("messages", [])
    roles = [m.get("role") for m in messages]
    expect(roles and roles[0] == "user",
           f"Messages must start with the user; roles are {roles}. Skip greetings before the "
           "customer's first turn (TODO 3)")
    expect(all(a != b for a, b in zip(roles, roles[1:], strict=False)),
           f"Roles must alternate; got {roles}. Join consecutive turns of the same role (TODO 3)")
    expect(roles[-1] == "assistant",
           f"Messages must end with the assistant; got {roles}. Drop unanswered customer turns "
           "at the end (TODO 3)")
    expect(roles == ["user", "assistant"],
           f"Expected roles ['user', 'assistant'] for the test chat; got {roles} (TODO 3)")
    expect(text_of(messages[0]) == "Hi, quick question.\nWhere is my order?",
           f"Consecutive customer turns should be joined with a newline; got {text_of(messages[0])!r}")
    expect(text_of(messages[1]) == "It ships today.",
           f"The assistant message should be the agent's answer; got {text_of(messages[1])!r}")
    for turns in ([{"role": "agent", "text": "Hi! How can I help?"}],
                  [{"role": "customer", "text": "Hello?"}]):
        result = call(module.to_record, {"chat_id": "t2", "turns": turns})
        expect(result is None,
               f"A chat with turns {[t['role'] for t in turns]} has no exchange to learn from; "
               f"to_record() should return None, not {result!r} (TODO 3)")
    print("to_record() writes valid Bedrock conversation records: user first, alternating, "
          "ending with the assistant")


def expected_counts():
    path = Path(os.environ.get("LAB_DIR", ".")) / "starter" / "support_chats.jsonl"
    if not path.is_file():
        path = workspace() / "support_chats.jsonl"
    module = load()
    chats = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    train, validation = module.split(chats)

    def usable(chat):
        roles = [t["role"] for t in chat["turns"]]
        return "customer" in roles and "agent" in roles[roles.index("customer"):]

    return {"train": sum(map(usable, train)), "validation": sum(map(usable, validation))}


def check_output():
    s3, kms = aws("s3"), aws("kms")
    names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
    expect(BUCKET in names, f"Bucket {BUCKET} not found. Click **Prepare data**.")
    key_arn = kms.describe_key(KeyId=KEY_ALIAS)["KeyMetadata"]["Arn"]
    key_id = key_arn.rsplit("/", 1)[-1]
    counts = expected_counts()
    for name in ("train", "validation"):
        key = f"{PREFIX}/{name}.jsonl"
        try:
            obj = s3.get_object(Bucket=BUCKET, Key=key)
        except s3.exceptions.NoSuchKey:
            fail(f"s3://{BUCKET}/{key} not found. Click **Prepare data**.")
        expect(obj.get("ServerSideEncryption") == "aws:kms",
               f"{key} is encrypted with {obj.get('ServerSideEncryption') or 'nothing'}; use SSE-KMS "
               "with the customer managed key (TODO 4), then prepare the data again")
        used = obj.get("SSEKMSKeyId") or ""
        expect(used in (KEY_ALIAS, key_arn, key_id),
               f"{key} is encrypted with {used!r}, not {KEY_ALIAS} (TODO 4)")
        lines = [line for line in obj["Body"].read().decode().splitlines() if line.strip()]
        expect(len(lines) == counts[name],
               f"{name}.jsonl has {len(lines)} records; expected {counts[name]}. Drop chats with no "
               "answered customer turn, and keep the others (TODO 3)")
        for number, line in enumerate(lines, 1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                fail(f"Line {number} of {name}.jsonl is not valid JSON")
            roles = [m["role"] for m in record.get("messages", [])]
            expect(record.get("schemaVersion") == SCHEMA and roles and roles[0] == "user"
                   and roles[-1] == "assistant"
                   and all(a != b for a, b in zip(roles, roles[1:], strict=False)),
                   f"Line {number} of {name}.jsonl isn't a valid conversation record (roles {roles})")
            pii = leftover_pii(line)
            expect(not pii, f"Line {number} of {name}.jsonl still contains personal data: {pii} "
                            "(TODOs 1 and 2)")
    print(f"{counts['train']} training and {counts['validation']} validation records, free of "
          f"emails, phone numbers and card numbers, are in s3://{BUCKET}/{PREFIX}/, encrypted with "
          f"{KEY_ALIAS}")


{"patterns": check_patterns, "cards": check_cards, "records": check_records,
 "output": check_output}[step]()
