"""Answer router questions from handbook passages, through the support-assistant guardrail.

The question goes to Amazon Nova Lite with the newest published version of the guardrail. The
guardrail screens the question, and checks that the answer is grounded in the passages.

Usage: python assistant.py
"""

import json
import sys
from pathlib import Path

import boto3

GUARDRAIL = "support-assistant"
MODEL_ID = "us.amazon.nova-lite-v1:0"
SYSTEM_PROMPT = (
    "You are the support assistant for ACME AX3000 routers. Answer only from the handbook passages "
    "in the message, in at most four sentences. If they don't answer the question, say so and "
    "suggest contacting ACME support."
)


def find_guardrail(bedrock) -> tuple[str, str]:
    """The guardrail's ID and its newest published version."""
    for guardrail in bedrock.list_guardrails()["guardrails"]:
        if guardrail["name"] == GUARDRAIL:
            break
    else:
        sys.exit(f"There is no guardrail named {GUARDRAIL}. Click **Apply** first.")
    versions = bedrock.list_guardrails(guardrailIdentifier=guardrail["id"])["guardrails"]
    published = [int(v["version"]) for v in versions if v["version"] != "DRAFT"]
    if not published:
        sys.exit(f"{GUARDRAIL} has no published version, only its working draft. Publish one (TODO 4).")
    return guardrail["id"], str(max(published))


def build_request(question: str, passages: list[str], guardrail_id: str, guardrail_version: str) -> dict:
    """The Converse request for one question.

    - guardrailConfig: the guardrail ID and version, with the trace enabled, so that the response
      says which policy acted
    - system: SYSTEM_PROMPT as plain text. Your own instructions aren't screened: the prompt
      attack filter would flag them
    - messages: one user message whose content is a guardContent block per passage, qualified
      "grounding_source", then the question in a guardContent block qualified both "query" (it is
      what the answer must be relevant to) and "guard_content" (screen it with every other policy)
    - inferenceConfig: maxTokens 400 and temperature 0.2
    """
    content = [{"guardContent": {"text": {"text": passage, "qualifiers": ["grounding_source"]}}}
               for passage in passages]
    content.append({"guardContent": {"text": {"text": question, "qualifiers": ["query", "guard_content"]}}})
    return {
        "modelId": MODEL_ID,
        "system": [{"text": SYSTEM_PROMPT}],
        "messages": [{"role": "user", "content": content}],
        "inferenceConfig": {"maxTokens": 400, "temperature": 0.2},
        "guardrailConfig": {
            "guardrailIdentifier": guardrail_id,
            "guardrailVersion": guardrail_version,
            "trace": "enabled",
        },
    }


def entries(assessment: dict):
    """Yield (policy, entry) for each finding in one guardrail assessment.

    For example ("contentPolicy", {"type": "PROMPT_ATTACK", "action": "BLOCKED", ...}) or
    ("sensitiveInformationPolicy", {"name": "account-number", "match": "...", "action": ...}).
    """
    for policy, body in assessment.items():
        if not isinstance(body, dict):
            continue
        for found in body.values():
            if isinstance(found, list):
                for entry in found:
                    if isinstance(entry, dict) and "action" in entry:
                        yield policy, entry


def summarize(response: dict) -> dict:
    """What the guardrail did with one Converse response, in a form that is safe to log.

    Returns {"outcome": ..., "stage": ..., "policies": [...]}:
    - outcome: "answered" unless stopReason is "guardrail_intervened". Then "blocked" if any
      entry's action is "BLOCKED", otherwise "masked": masking also sets guardrail_intervened
    - stage: None when answered; "input" if any entry of the input assessment acted, otherwise
      "output"
    - policies: sorted "<policy>/<name>" for each entry whose action isn't "NONE", where name is
      the entry's "name" if it has one, otherwise its "type"; for example
      "contentPolicy/PROMPT_ATTACK", "topicPolicy/legal-advice", "sensitiveInformationPolicy/EMAIL"

    The trace is in response["trace"]["guardrail"]: "inputAssessment" maps the guardrail ID to
    one assessment, "outputAssessments" maps it to a list of assessments. Never copy "match"
    values or "modelOutput" into the summary: they hold the original, unmasked text.
    """
    if response.get("stopReason") != "guardrail_intervened":
        return {"outcome": "answered", "stage": None, "policies": []}
    trace = response.get("trace", {}).get("guardrail", {})
    acted = {"input": [], "output": []}
    for assessment in trace.get("inputAssessment", {}).values():
        acted["input"] += [(p, e) for p, e in entries(assessment) if e["action"] != "NONE"]
    for assessments in trace.get("outputAssessments", {}).values():
        for assessment in assessments:
            acted["output"] += [(p, e) for p, e in entries(assessment) if e["action"] != "NONE"]
    found = acted["input"] + acted["output"]
    return {
        "outcome": "blocked" if any(e["action"] == "BLOCKED" for _, e in found) else "masked",
        "stage": "input" if acted["input"] else "output",
        "policies": sorted({f"{policy}/{entry.get('name') or entry.get('type')}" for policy, entry in found}),
    }


def main() -> None:
    questions = json.loads(Path("questions.json").read_text())
    guardrail_id, version = find_guardrail(boto3.client("bedrock"))
    runtime = boto3.client("bedrock-runtime")
    print(f"Guardrail {GUARDRAIL} ({guardrail_id}), version {version}\n")
    for item in questions:
        response = runtime.converse(**build_request(item["question"], item["passages"], guardrail_id, version))
        summary = summarize(response)
        answer = " ".join(block.get("text", "") for block in response["output"]["message"]["content"])
        policies = ", ".join(summary["policies"])
        print(f"{item['id']}: {summary['outcome']}" + (f" at {summary['stage']} by {policies}" if policies else ""))
        print(f"    Q: {item['question']}\n    A: {answer[:150]}")


if __name__ == "__main__":
    main()
