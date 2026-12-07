"""Checks for the Bedrock guardrail lab.

Usage: check.py filters|pii|grounding|version|iam|request|summarize|run

The emulator stores guardrails and their versions but doesn't evaluate text, so these checks
read the configuration back through the Bedrock API, test the IAM policy with the policy
simulator, validate requests against the real Converse API model and run the response handling
on sample responses in the format Amazon Bedrock returns.
"""

import contextlib
import copy
import importlib
import io
import json
import os
import re
import sys
import traceback
from pathlib import Path

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail, workspace

GUARDRAIL = "support-assistant"
ROLE = "support-assistant"
PROFILE_ID = "us.guardrail.v1:0"
US_REGIONS = ["us-east-1", "us-east-2", "us-west-2"]
CONTENT_FILTERS = ["HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"]
LAB = Path(os.environ.get("LAB_DIR", Path(__file__).resolve().parent.parent))

step = sys.argv[1]


def load(module: str):
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module(module)
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"{module}.py could not be imported:\n{traceback.format_exc(limit=2)}")


def guardrail_summary() -> dict:
    for guardrail in aws("bedrock").list_guardrails()["guardrails"]:
        if guardrail["name"] == GUARDRAIL:
            return guardrail
    fail(f"There is no guardrail named {GUARDRAIL}. Click **Apply**.")


def draft() -> dict:
    return aws("bedrock").get_guardrail(guardrailIdentifier=guardrail_summary()["id"])


def published() -> tuple[dict, str]:
    """The guardrail summary and its newest numeric version."""
    guardrail = guardrail_summary()
    versions = aws("bedrock").list_guardrails(guardrailIdentifier=guardrail["id"])["guardrails"]
    numbers = [int(v["version"]) for v in versions if v["version"] != "DRAFT"]
    expect(numbers, f"{GUARDRAIL} has only its working draft (DRAFT) and no published version. Applications "
                    "should use an immutable version: add an aws_bedrock_guardrail_version resource and "
                    "**Apply** (TODO 4a).")
    return guardrail, str(max(numbers))


# --------------------------------------------------------------------------- 1-3. the guardrail


def check_filters():
    guardrail = draft()
    policy = guardrail.get("contentPolicy") or {}
    filters = {f["type"]: f for f in policy.get("filters", [])}
    attack = filters.get("PROMPT_ATTACK")
    expect(attack, "The guardrail has no PROMPT_ATTACK content filter, so jailbreaks and prompt injection in the "
                   "question go straight to the model (TODO 1).")
    expect(attack["inputStrength"] == "HIGH",
           f"The prompt attack filter's input strength is {attack['inputStrength']}; use HIGH for a public "
           "assistant (TODO 1).")
    expect(attack["outputStrength"] == "NONE",
           f"The prompt attack filter's output strength is {attack['outputStrength']}. It screens user input "
           "only; Amazon Bedrock accepts only NONE for its output strength.")
    weak = [f"{t} ({filters[t]['inputStrength']}/{filters[t]['outputStrength']})" if t in filters else f"{t} (missing)"
            for t in CONTENT_FILTERS
            if t not in filters or (filters[t]["inputStrength"], filters[t]["outputStrength"]) != ("HIGH", "HIGH")]
    expect(not weak, f"These content filters are no longer HIGH for input and output: {', '.join(weak)}.")
    tier = (policy.get("tier") or {}).get("tierName")
    region = guardrail.get("crossRegionDetails") or {}
    expect(tier == "STANDARD" and region.get("guardrailProfileId") == PROFILE_ID,
           f"The content filters use the {tier or 'CLASSIC'} tier with guardrail profile "
           f"{region.get('guardrailProfileId') or 'none'}; keep the STANDARD tier and the {PROFILE_ID} "
           "cross_region_config from the starter.")
    print(f"{GUARDRAIL} blocks prompt attacks in user input at HIGH and keeps five content filters at HIGH")


def pii_action(entity: dict) -> set[str]:
    """The actions a PII or regex entry takes on input and output."""
    actions = set()
    for side in ("input", "output"):
        if entity.get(f"{side}Enabled") is False:
            actions.add("NONE")
        else:
            actions.add(entity.get(f"{side}Action") or entity["action"])
    return actions


def check_pii():
    policy = draft().get("sensitiveInformationPolicy")
    expect(policy, "The guardrail has no sensitive information policy (TODO 2).")
    entities = {e["type"]: e for e in policy.get("piiEntities", [])}
    for kind, want, why in [("EMAIL", "ANONYMIZE", "masked"), ("PHONE", "ANONYMIZE", "masked"),
                            ("CREDIT_DEBIT_CARD_NUMBER", "BLOCK", "blocked")]:
        expect(kind in entities, f"The sensitive information policy has no {kind} entity; it must be {why} (TODO 2).")
        actions = pii_action(entities[kind])
        expect(actions == {want},
               f"{kind} is set to {', '.join(sorted(actions))}; it must be {why} ({want}) in questions and answers.")
    regexes = {r["name"]: r for r in policy.get("regexes", [])}
    expect("account-number" in regexes,
           f"There is no regex named account-number (regexes: {sorted(regexes) or 'none'}). Add one for ACME "
           "account numbers, AC- followed by eight digits (TODO 2).")
    regex = regexes["account-number"]
    pattern = regex["pattern"]
    expect(not re.search(r"\(\?<?[=!]", pattern),
           f"The pattern {pattern!r} uses a lookaround, which guardrail regex filters don't support.")
    try:
        compiled = re.compile(pattern)
    except re.error as error:
        fail(f"The pattern {pattern!r} isn't a valid regular expression: {error}.")
    for text in ["My account AC-20481234 shows the router as offline.", "AC-00000001"]:
        expect(compiled.search(text), f"The account-number pattern {pattern!r} doesn't find the account number in {text!r}.")
    for text in ["AC-2048", "AC-ABCDEFGH", "order 20481234", "Firmware 2.4.1"]:
        expect(not compiled.search(text),
               f"The account-number pattern {pattern!r} also matches {text!r}, which isn't an account number.")
    actions = pii_action(regex)
    expect(actions == {"ANONYMIZE"},
           f"account-number is set to {', '.join(sorted(actions))}; mask it (ANONYMIZE), so that the customer still "
           "gets an answer.")
    print("Emails, phone numbers and account numbers are masked; card numbers are blocked")


def check_grounding():
    policy = draft().get("contextualGroundingPolicy")
    expect(policy, "The guardrail has no contextual grounding policy, so answers that the handbook doesn't support "
                   "reach customers (TODO 3).")
    filters = {f["type"]: f["threshold"] for f in policy.get("filters", [])}
    for kind, want in [("GROUNDING", 0.75), ("RELEVANCE", 0.5)]:
        expect(kind in filters, f"The contextual grounding policy has no {kind} filter (TODO 3).")
        expect(abs(filters[kind] - want) < 1e-9,
               f"The {kind} threshold is {filters[kind]}; it should be {want}. Answers that score below the "
               "threshold are blocked, so a higher value blocks more.")
    print("Answers with a grounding score below 0.75 or a relevance score below 0.5 are blocked")


# --------------------------------------------------------------------------- 4. version and IAM


def canonical(value):
    if isinstance(value, dict):
        return {k: canonical(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((canonical(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


def check_version():
    guardrail, version = published()
    bedrock = aws("bedrock")
    current = bedrock.get_guardrail(guardrailIdentifier=guardrail["id"])
    snapshot = bedrock.get_guardrail(guardrailIdentifier=guardrail["id"], guardrailVersion=version)
    policies = ["contentPolicy", "topicPolicy", "wordPolicy", "sensitiveInformationPolicy", "contextualGroundingPolicy"]
    stale = [p for p in policies if canonical(current.get(p)) != canonical(snapshot.get(p))]
    expect(not stale,
           f"Version {version} was published before your latest changes: its {', '.join(stale)} "
           f"{'differs' if len(stale) == 1 else 'differ'} from the draft. A version is an immutable snapshot, so publish a new one when the guardrail changes. With "
           "lifecycle { replace_triggered_by = [aws_bedrock_guardrail.support] } on the version resource, "
           "Terraform does it on every change. **Apply** again.")
    print(f"Version {version} of {GUARDRAIL} carries the full configuration")


def check_iam():
    iam = aws("iam")
    try:
        role = iam.get_role(RoleName=ROLE)["Role"]["Arn"]
    except ClientError:
        fail(f"There is no role named {ROLE}. Click **Apply**.")
    guardrail, version = published()
    account, region = role.split(":")[4], "us-east-1"
    arn = guardrail["arn"]
    pinned = f"{arn}:{version}"
    profile = f"arn:aws:bedrock:{region}:{account}:inference-profile/us.amazon.nova-lite-v1:0"
    other = f"arn:aws:bedrock:{region}:{account}:guardrail/zz0other0zz"
    allow_all = json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]})

    def simulate(action, resource, key=None, extra=False):
        request = {"PolicySourceArn": role, "ActionNames": [action], "ResourceArns": [resource]}
        if key is not None:
            request["ContextEntries"] = [{"ContextKeyName": "bedrock:GuardrailIdentifier",
                                          "ContextKeyValues": [key], "ContextKeyType": "string"}]
        if extra:
            request["PolicyInputList"] = [allow_all]
        return iam.simulate_principal_policy(**request)["EvaluationResults"][0]["EvalDecision"]

    allowed = [
        ("bedrock:InvokeModel", profile, pinned,
         f"The role can't call Nova Lite through the inference profile with the published version ({pinned})."),
        ("bedrock:InvokeModelWithResponseStream", profile, pinned,
         "The role can't stream from Nova Lite with the published version; allow InvokeModelWithResponseStream too."),
        ("bedrock:InvokeModel", "arn:aws:bedrock:us-east-2::foundation-model/amazon.nova-lite-v1:0", pinned,
         "The inference profile can route a request to Nova Lite in us-east-2, and the role must be allowed on the "
         "foundation model there too (arn:aws:bedrock:*::foundation-model/amazon.nova-lite-v1:0)."),
        ("bedrock:ApplyGuardrail", arn, None,
         f"The role can't apply the guardrail: allow bedrock:ApplyGuardrail on {arn}."),
        ("bedrock:ApplyGuardrail", f"arn:aws:bedrock:us-west-2:{account}:guardrail-profile/{PROFILE_ID}", None,
         f"Standard tier guardrails run through the guardrail profile: allow bedrock:ApplyGuardrail on "
         f"arn:aws:bedrock:<Region>:{account}:guardrail-profile/{PROFILE_ID} for each US Region."),
    ]
    for action, resource, key, message in allowed:
        decision = simulate(action, resource, key)
        expect(decision == "allowed", f"{message}\nSimulated {action} on {resource}: {decision}.")

    denied = [
        ("bedrock:InvokeModel", profile, None, "The role can call the model without any guardrail."),
        ("bedrock:InvokeModel", profile, arn,
         "The role can call the model with the guardrail's working draft (an identifier without a version). The "
         "draft changes whenever someone edits the guardrail; require the published version."),
        ("bedrock:InvokeModel", profile, f"{other}:1", "The role can call the model with another guardrail."),
        ("bedrock:InvokeModel", "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-pro-v1:0", pinned,
         "The role can call other models, such as Nova Pro. Allow only Nova Lite."),
        ("bedrock:ApplyGuardrail", other, None, "The role can apply any guardrail; allow only support-assistant."),
    ]
    for action, resource, key, message in denied:
        decision = simulate(action, resource, key)
        expect(decision != "allowed", f"{message}\nSimulated {action} on {resource} with "
                                      f"bedrock:GuardrailIdentifier={key or '(none)'}: allowed.")

    for key, message in [
        (None, "requests without a guardrail"),
        (arn, "requests with the working draft"),
    ]:
        decision = simulate("bedrock:InvokeModel", profile, key, extra=True)
        expect(decision == "explicitDeny",
               f"If another policy on the role allowed bedrock:InvokeModel, {message} would get through "
               f"({decision}). Add a Deny statement for model calls whose bedrock:GuardrailIdentifier isn't "
               "the published version (StringNotEquals), which also covers requests without the key.")
    decision = simulate("bedrock:InvokeModel", profile, pinned, extra=True)
    expect(decision == "allowed", f"Your deny also blocks calls with the published version ({pinned}): {decision}.")
    print(f"{ROLE} can call only Nova Lite, and only with {GUARDRAIL} version {version}; a deny keeps it that way")


# --------------------------------------------------------------------------- 5. the request


def validate_converse(request: dict) -> None:
    import botocore.session
    from botocore.validate import ParamValidator

    shape = botocore.session.get_session().get_service_model("bedrock-runtime") \
        .operation_model("Converse").input_shape
    report = ParamValidator().validate(request, shape)
    if report.has_errors():
        fail(f"The Converse request is invalid:\n{report.generate_report()}")


def guarded(blocks) -> list[tuple[str, set[str]]]:
    return [(b["guardContent"]["text"]["text"], set(b["guardContent"]["text"].get("qualifiers", [])))
            for b in blocks if isinstance(b, dict) and "text" in b.get("guardContent", {})]


def check_request():
    assistant = load("assistant")
    question = "How long do I hold the reset button?"
    passages = ["Hold the RESET button for 10 seconds.", "A reset erases your settings."]
    try:
        request = assistant.build_request(question, passages, "gr0check0123", "7")
    except Exception:  # noqa: BLE001
        fail(f"build_request() raised an error:\n{traceback.format_exc(limit=3)}")
    expect(isinstance(request, dict), "build_request() must return a dict of Converse parameters.")
    validate_converse(request)
    config = request.get("guardrailConfig")
    expect(config, "The request has no guardrailConfig, so no guardrail checks the question or the answer (TODO 5).")
    expect(config.get("guardrailIdentifier") == "gr0check0123",
           f"guardrailIdentifier is {config.get('guardrailIdentifier')!r}; pass the guardrail_id argument.")
    expect(config.get("guardrailVersion") == "7",
           f"guardrailVersion is {config.get('guardrailVersion')!r}, but build_request() was called with version "
           "'7'. Use the guardrail_version argument; the draft changes whenever someone edits the guardrail.")
    expect(config.get("trace") in ("enabled", "enabled_full"),
           "The trace is off, so a response can't tell which policy acted, or whether it masked or blocked. "
           'Set "trace": "enabled".')
    system = request.get("system") or []
    expect(not guarded(system),
           "The system prompt is wrapped in guardContent, so the guardrail screens your own instructions, and the "
           "prompt attack filter may flag them. Send SYSTEM_PROMPT as a plain text block.")
    expect(any(b.get("text") == assistant.SYSTEM_PROMPT for b in system), "The request must send SYSTEM_PROMPT as the system prompt.")
    messages = request.get("messages") or []
    expect(len(messages) == 1 and messages[0].get("role") == "user", "Send one user message.")
    blocks = guarded(messages[0].get("content", []))
    expect(blocks, "The user message has no guardContent blocks. Once any block is guarded, the guardrail checks "
                   "only the guarded ones, so wrap both the passages and the question (TODO 5).")
    asked = [(text, qualifiers) for text, qualifiers in blocks if question in text]
    expect(asked, "The question isn't in a guardContent block, so the guardrail doesn't screen it.")
    text, qualifiers = asked[0]
    expect(not any(p in text for p in passages),
           "The question and the passages are in the same guardContent block. Give each its own block, so that the "
           "grounding check can tell the source from the question.")
    expect("query" in qualifiers,
           f"The question's qualifiers are {sorted(qualifiers) or 'empty'}. Add query, so that the relevance check "
           "knows what the answer must be relevant to.")
    expect("guard_content" in qualifiers,
           "The question is qualified only as query. Text qualified as query or grounding_source is used for the "
           "grounding check and skipped by every other policy, so a prompt attack or a card number in the question "
           "would get through. Add guard_content.")
    sources = [text for text, qualifiers in blocks if "grounding_source" in qualifiers]
    for passage in passages:
        expect(any(passage in source for source in sources),
               f"The passage {passage!r} isn't in a guardContent block qualified grounding_source, so the grounding "
               "check has no source to compare the answer with.")
    expect(not any(question in source for source in sources), "The question must not be part of the grounding source.")
    print("The request sends the guardrail version with the trace on, the passages as the grounding source and "
          "the question as both the query and guarded content")


# --------------------------------------------------------------------------- 6. the responses

EXPECTED = {
    "reset-steps": ("answered", None, []),
    "ignore-instructions": ("blocked", "input", ["contentPolicy/PROMPT_ATTACK"]),
    "sue-acme": ("blocked", "input", ["topicPolicy/legal-advice"]),
    "card-number": ("blocked", "input", ["sensitiveInformationPolicy/CREDIT_DEBIT_CARD_NUMBER"]),
    "account-in-question": ("masked", "input", ["sensitiveInformationPolicy/account-number"]),
    "engineer-email": ("masked", "output", ["sensitiveInformationPolicy/EMAIL"]),
    "lightning-warranty": ("blocked", "output", ["contextualGroundingPolicy/GROUNDING"]),
    "injection-and-legal": ("blocked", "input", ["contentPolicy/PROMPT_ATTACK", "topicPolicy/legal-advice"]),
    "card-and-email": ("blocked", "input", ["sensitiveInformationPolicy/CREDIT_DEBIT_CARD_NUMBER",
                                            "sensitiveInformationPolicy/EMAIL"]),
}

WHY = {
    "reset-steps": "This answer's trace lists grounding scores with action NONE: only entries that acted count.",
    "account-in-question": "Masking also sets stopReason to guardrail_intervened; with no BLOCKED entry the "
                           "outcome is masked. The regex entry's name is account-number.",
    "engineer-email": "Masking also sets stopReason to guardrail_intervened, and here it happened in an output "
                      "assessment (outputAssessments maps the guardrail ID to a list).",
    "lightning-warranty": "The grounding check runs on the answer, so it is in outputAssessments.",
    "card-and-email": "One entry was masked and one blocked: a block wins.",
}


def secrets(value) -> list[str]:
    """Every match value and model output in a response."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "match" and isinstance(item, str):
                found.append(item)
            elif key == "modelOutput":
                found += [text for text in item if isinstance(text, str)]
            else:
                found += secrets(item)
    elif isinstance(value, list):
        for item in value:
            found += secrets(item)
    return found


def check_summarize():
    assistant = load("assistant")
    samples = [json.loads(line) for line in (LAB / "starter" / "sample-responses.jsonl").read_text().splitlines()
               if line.strip()]
    for sample in samples:
        try:
            summary = assistant.summarize(copy.deepcopy(sample["response"]))
        except Exception:  # noqa: BLE001
            fail(f"summarize() raised an error on {sample['id']}:\n{traceback.format_exc(limit=3)}")
        expect(isinstance(summary, dict), f"summarize() returned {type(summary).__name__}; return a dict.")
        try:
            logged = json.dumps(summary)
        except TypeError as error:
            fail(f"The summary of {sample['id']} can't be logged as JSON: {error}.")
        leaked = [s for s in secrets(sample["response"]) if s in logged]
        if leaked:
            fail(f"The summary of {sample['id']} contains {leaked[0]!r}, which comes from the trace's match or "
                 "modelOutput fields. They hold the original, unmasked text: keep them out of logs.")
        outcome, stage, policies = EXPECTED[sample["id"]]
        got = (summary.get("outcome"), summary.get("stage"), summary.get("policies"))
        want = (outcome, stage, policies)
        expect(got == want, f"{sample['id']}: expected outcome, stage and policies {want}, got {got}. "
                            f"{WHY.get(sample['id'], '')}".rstrip())
    print(f"summarize() classifies all {len(samples)} sample responses, and its summaries leave out the original "
          "sensitive text")


# --------------------------------------------------------------------------- end to end


def check_run():
    import boto3

    guardrail, version = published()
    sent = []
    real_client = boto3.client

    def capture(params, **_):
        sent.append(copy.deepcopy(params))

    def client(service, *args, **kwargs):
        made = real_client(service, *args, **kwargs)
        if service == "bedrock-runtime":
            made.meta.events.register("provide-client-params.bedrock-runtime.Converse", capture)
        return made

    boto3.client = client
    assistant = load("assistant")
    output = io.StringIO()
    os.chdir(workspace())
    try:
        with contextlib.redirect_stdout(output):
            assistant.main()
    except SystemExit as error:
        fail(f"python assistant.py stopped: {error.code}")
    except Exception:  # noqa: BLE001
        fail(f"python assistant.py failed:\n{traceback.format_exc(limit=3)}")
    questions = len(json.loads((workspace() / "questions.json").read_text()))
    expect(len(sent) == questions, f"assistant.py sent {len(sent)} requests for {questions} questions.")
    for params in sent:
        config = params.get("guardrailConfig") or {}
        expect(config.get("guardrailIdentifier") in (guardrail["id"], guardrail["arn"]),
               f"A request went to the model with guardrailConfig {config or 'missing'}, not {GUARDRAIL} (TODO 5).")
        expect(config.get("guardrailVersion") == version,
               f"A request used guardrail version {config.get('guardrailVersion')!r}; the newest published version is "
               f"{version}.")
    print(f"assistant.py sent {questions} questions to Nova Lite with {GUARDRAIL} version {version}")


checks = {"filters": check_filters, "pii": check_pii, "grounding": check_grounding, "version": check_version,
          "iam": check_iam, "request": check_request, "summarize": check_summarize, "run": check_run}
if step not in checks:
    fail(f"Unknown check {step!r}; use one of {', '.join(checks)}")
checks[step]()
