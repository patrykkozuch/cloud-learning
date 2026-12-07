"""Checks for the generative AI usage and cost lab.

Usage: check.py profile|budget|request|retries|cost|tenants|run
"""

import importlib
import json
import math
import random
import re
import subprocess
import sys
import time
import traceback

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail, workspace

APPLICATION = "support-assistant"
BUDGET = "genai-support-assistant"
TOPIC = "genai-cost-alerts"
NAMESPACE = "GenAI/Usage"
RATES = {"input": 0.0003, "output": 0.0025, "cache_read": 0.00003, "cache_write": 0.000375}

# Learner code must not really sleep or draw random numbers during the checks. Patch before the
# learner's module is imported, so that `from time import sleep` gets the patched functions too.
SLEEPS: list[float] = []
RANDOM = {"high": True}
time.sleep = SLEEPS.append  # type: ignore[assignment]
random.uniform = lambda a, b: b if RANDOM["high"] else a  # type: ignore[assignment]
random.random = lambda: 1.0 if RANDOM["high"] else 0.0  # type: ignore[assignment]

step = sys.argv[1]


def load(module: str):
    sys.path.insert(0, str(workspace()))
    try:
        return importlib.import_module(module)
    except Exception:  # noqa: BLE001 - show the learner what broke
        fail(f"{module}.py could not be imported:\n{traceback.format_exc(limit=2)}")


def close(a, b, tolerance=1e-12) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def account_id() -> str:
    return aws("sts").get_caller_identity()["Account"]


# --------------------------------------------------------------------------- infrastructure


def check_profile():
    bedrock = aws("bedrock")
    profiles = [p for page in bedrock.get_paginator("list_inference_profiles").paginate(typeEquals="APPLICATION")
                for p in page["inferenceProfileSummaries"] if p["inferenceProfileName"] == APPLICATION]
    expect(profiles, f"There is no application inference profile named {APPLICATION}. Click **Apply**.")
    profile = profiles[0]
    regions = sorted({m["modelArn"].split(":")[3] for m in profile.get("models", [])})
    expect(len(regions) > 1,
           f"The profile serves the model from {regions} only: it copies one Region's foundation model. "
           "Copy the US cross-Region profile (data.aws_bedrock_inference_profile.nova_lite_us) so that "
           "requests can use spare capacity in other US Regions (TODO 1).")
    tags = {t["key"]: t["value"] for t in bedrock.list_tags_for_resource(resourceARN=profile["inferenceProfileArn"])["tags"]}
    want = {"team": "support", "app": APPLICATION}
    missing = {k: v for k, v in want.items() if tags.get(k) != v}
    expect(not missing,
           f"The profile's tags are {tags or 'empty'}; it needs {want}. Usage through the profile is "
           "attributed to these tags once they are activated as cost allocation tags (TODO 1).")
    print(f"The {APPLICATION} profile routes across {', '.join(regions)} and carries the team and app tags")


def check_budget():
    budgets, account = aws("budgets"), account_id()
    try:
        budget = budgets.describe_budget(AccountId=account, BudgetName=BUDGET)["Budget"]
    except ClientError:
        fail(f"There is no budget named {BUDGET}. Click **Apply**.")
    expect(budget.get("BudgetType") == "COST" and budget.get("TimeUnit") == "MONTHLY"
           and close(budget.get("BudgetLimit", {}).get("Amount"), 300),
           f"The budget should be a monthly COST budget of 300 USD; it is {budget.get('TimeUnit')} "
           f"{budget.get('BudgetType')} with a limit of {budget.get('BudgetLimit')}.")
    filters = budget.get("CostFilters") or {}
    expect(filters,
           "The budget counts the spend of the whole account, so other teams' spend uses up the support "
           "assistant's budget. Add a cost_filter named TagKeyValue with the value "
           "\"user:app$support-assistant\" (TODO 2).")
    values = filters.get("TagKeyValue", [])
    expect(values == ["user:app$support-assistant"],
           f"The budget's filters are {filters}. User-defined cost allocation tags are written "
           "user:<key>$<value>, so the filter is TagKeyValue = [\"user:app$support-assistant\"] (TODO 2).")

    notifications = budgets.describe_notifications_for_budget(AccountId=account, BudgetName=BUDGET)["Notifications"]
    found = {(n["NotificationType"], n.get("ComparisonOperator"), float(n["Threshold"]), n.get("ThresholdType", "PERCENTAGE")): n
             for n in notifications}
    wanted = [("ACTUAL", "GREATER_THAN", 80.0, "PERCENTAGE"), ("FORECASTED", "GREATER_THAN", 100.0, "PERCENTAGE")]
    if ("ACTUAL", "GREATER_THAN", 80.0, "PERCENTAGE") not in found and ("FORECASTED", "GREATER_THAN", 100.0, "PERCENTAGE") not in found:
        fail("The budget only speaks up once the money is spent. Notify when the ACTUAL spend passes 80% "
             "and when the FORECASTED spend passes 100% of the limit (TODO 2).")
    for key in wanted:
        expect(key in found, f"The budget has no notification for {key[0]} spend above {key[2]:.0f}% (TODO 2). "
                             f"It has: {sorted((k[0], k[2]) for k in found)}.")
        subscribers = budgets.describe_subscribers_for_notification(
            AccountId=account, BudgetName=BUDGET, Notification=found[key])["Subscribers"]
        expect(any(s["SubscriptionType"] == "SNS" and s["Address"].endswith(f":{TOPIC}") for s in subscribers),
               f"The {key[0]} notification should go to the {TOPIC} topic; its subscribers are {subscribers}.")
    print("The budget counts only the assistant's tagged spend and warns at 80% actual and 100% forecasted")


# --------------------------------------------------------------------------- the request


def validate_converse(request: dict) -> None:
    import botocore.session
    from botocore.validate import ParamValidator

    shape = botocore.session.get_session().get_service_model("bedrock-runtime") \
        .operation_model("Converse").input_shape
    report = ParamValidator().validate(request, shape)
    if report.has_errors():
        fail(f"The Converse request is invalid:\n{report.generate_report()}")


def check_request():
    assistant = load("assistant")
    arn = "arn:aws:bedrock:us-east-1:000000000000:application-inference-profile/check12345"
    handbook, question = "# Handbook\nAnswer from this handbook only.", "Why is the light red?"
    try:
        request = assistant.build_request(arn, handbook, question, "isp-east")
    except Exception:  # noqa: BLE001
        fail(f"build_request() raised an error:\n{traceback.format_exc(limit=3)}")
    expect(isinstance(request, dict), f"build_request() returned {request!r}; it must return a dict.")
    validate_converse(request)
    expect(request.get("modelId") == arn,
           f"modelId is {request.get('modelId')!r}. Use the application inference profile's ARN, which "
           "build_request() receives; calls straight to us.amazon.nova-lite-v1:0 carry no app tag (TODO 3).")
    system = request.get("system") or []
    expect(system[:1] == [{"text": handbook}],
           f"system should start with the handbook as a text block; it is {system!r} (TODO 3).")
    expect(system[1:2] == [{"cachePoint": {"type": "default"}}],
           "Put a cache point right after the handbook, {\"cachePoint\": {\"type\": \"default\"}}, so that "
           "Bedrock caches the long prefix every ticket shares (TODO 3).")
    messages = request.get("messages", [])
    expect(len(messages) == 1 and messages[0].get("role") == "user"
           and messages[0].get("content") == [{"text": question}],
           f"messages should be one user message holding only the question; got {messages!r}. The handbook "
           "belongs in system, where it can be cached (TODO 3).")
    config = request.get("inferenceConfig") or {}
    expect(config.get("maxTokens") == 400 and close(config.get("temperature"), 0.2),
           f"inferenceConfig is {config}; use maxTokens 400 and temperature 0.2. maxTokens caps the most "
           "expensive tokens, the output (TODO 3).")
    expect(request.get("requestMetadata") == {"application": APPLICATION, "tenant": "isp-east"},
           f"requestMetadata is {request.get('requestMetadata')!r}; it should be "
           f"{{'application': '{APPLICATION}', 'tenant': 'isp-east'}}, which Bedrock writes to the "
           "invocation logs (TODO 3).")
    print("build_request() calls the profile, caches the handbook, caps the output and tags the tenant")


# --------------------------------------------------------------------------- retries

CODES = ["ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException", "InternalServerException",
         "ValidationException", "AccessDeniedException", "ModelTimeoutException"]


class FakeExceptions:
    pass


for _code in CODES:
    setattr(FakeExceptions, _code, type(_code, (ClientError,), {}))


class FakeRuntime:
    """Raises the scripted error codes in order, then answers."""

    exceptions = FakeExceptions

    def __init__(self, script, forever: str | None = None):
        self.script, self.forever, self.calls = list(script), forever, 0

    def converse(self, **request):
        self.calls += 1
        code = self.script.pop(0) if self.script else self.forever
        if code:
            raise getattr(FakeExceptions, code)({"Error": {"Code": code, "Message": "Simulated"}}, "Converse")
        return {"output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
                "usage": {"inputTokens": 5, "outputTokens": 5, "totalTokens": 10}, "stopReason": "end_turn"}


def run_retries(assistant, client, high=True, **kwargs):
    SLEEPS.clear()
    RANDOM["high"] = high
    try:
        return assistant.converse_with_retries(client, {"modelId": "m", "messages": []}, **kwargs), None
    except ClientError as error:
        return None, error.response["Error"]["Code"]
    except Exception:  # noqa: BLE001
        fail(f"converse_with_retries() raised an unexpected error:\n{traceback.format_exc(limit=3)}")


def check_retries():
    assistant = load("assistant")
    client = FakeRuntime(["ThrottlingException", "ThrottlingException"])
    result, error = run_retries(assistant, client)
    expect(error is None,
           f"Two ThrottlingExceptions in a row stopped the call with {error} after {client.calls} attempt(s). "
           "Throttling is temporary: retry it with a growing, random delay (TODO 4).")
    expect(isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], dict),
           f"converse_with_retries() returned {result!r}; return (response, retries).")
    expect(result[1] == 2 and client.calls == 3,
           f"The call succeeded on attempt 3, so retries should be 2; got {result[1]} after {client.calls} calls.")
    high = list(SLEEPS)
    expect(len(high) == 2 and close(high[0], 0.5, 1e-6) and close(high[1], 1.0, 1e-6),
           f"With the largest random values, the delays before retries 1 and 2 should be 0.5 and 1.0 seconds "
           f"(base_delay * 2 ** (n - 1)); they were {high}.")
    run_retries(assistant, FakeRuntime(["ThrottlingException", "ThrottlingException"]), high=False)
    low = list(SLEEPS)
    expect(low != high,
           f"The delays were {high} whatever the random numbers. Without jitter, every client throttled at "
           "the same moment retries at the same moment again. Sleep random.uniform(0, delay) (TODO 4).")
    expect(all(close(d, 0, 1e-9) for d in low),
           f"With the smallest random values the delays were {low}; full jitter draws between 0 and the delay.")

    for code in ("ValidationException", "AccessDeniedException"):
        client = FakeRuntime([code])
        result, error = run_retries(assistant, client)
        expect(error == code and client.calls == 1 and not SLEEPS,
               f"A {code} was retried ({client.calls} calls). It means the request or the permissions are "
               "wrong, so the same request fails again: raise it at once (TODO 4).")

    client = FakeRuntime(["ServiceUnavailableException", "ModelNotReadyException", "InternalServerException"])
    result, error = run_retries(assistant, client)
    expect(error is None and result[1] == 3,
           f"ServiceUnavailableException, ModelNotReadyException and InternalServerException are in RETRYABLE; "
           f"after them the call should succeed with 3 retries, but it ended with {error or result}.")

    client = FakeRuntime([], forever="ThrottlingException")
    result, error = run_retries(assistant, client, max_attempts=8)
    expect(error == "ThrottlingException",
           "When every attempt is throttled, converse_with_retries() should raise the last ThrottlingException.")
    expect(client.calls == 8, f"max_attempts=8 means 8 calls in total; there were {client.calls}.")
    expect([round(d, 6) for d in SLEEPS] == [0.5, 1.0, 2.0, 4.0, 8.0, 8.0, 8.0],
           f"The delays were {SLEEPS}; they should double from 0.5 seconds and stop growing at max_delay "
           "(8 seconds): [0.5, 1, 2, 4, 8, 8, 8].")
    print("converse_with_retries() retries transient errors with capped exponential backoff and full jitter")


# --------------------------------------------------------------------------- costs


def ref_cost(usage):
    return (usage["inputTokens"] * RATES["input"] + usage["outputTokens"] * RATES["output"]
            + usage.get("cacheReadInputTokens", 0) * RATES["cache_read"]
            + usage.get("cacheWriteInputTokens", 0) * RATES["cache_write"]) / 1000


def check_cost():
    assistant = load("assistant")

    def cost(usage):
        try:
            return assistant.request_cost(dict(usage), dict(RATES))
        except KeyError as error:
            fail(f"request_cost({usage}) raised KeyError {error}. The cache fields are missing when nothing "
                 "was cached: use usage.get(..., 0) (TODO 5).")
        except Exception:  # noqa: BLE001
            fail(f"request_cost() raised an error:\n{traceback.format_exc(limit=3)}")

    plain = {"inputTokens": 1340, "outputTokens": 250, "totalTokens": 1590}
    expect(close(cost(plain), ref_cost(plain)),
           f"request_cost({plain}) returned {cost(plain)}; expected {ref_cost(plain):.8f} "
           "(rates are per 1,000 tokens).")
    hit = {"inputTokens": 40, "outputTokens": 250, "totalTokens": 1590, "cacheReadInputTokens": 1300}
    got = cost(hit)
    if close(got, (40 * RATES["input"] + 250 * RATES["output"]) / 1000):
        fail("request_cost() ignores the 1,300 tokens read from the cache. With prompt caching, inputTokens "
             "counts only the uncached input; cache reads are billed at the cache_read rate (TODO 5).")
    expect(close(got, ref_cost(hit)), f"request_cost({hit}) returned {got}; expected {ref_cost(hit):.8f} (TODO 5).")
    write = {"inputTokens": 40, "outputTokens": 250, "totalTokens": 1590, "cacheWriteInputTokens": 1300}
    expect(close(cost(write), ref_cost(write)),
           f"request_cost({write}) returned {cost(write)}; expected {ref_cost(write):.8f}. Writing to the cache "
           "has its own rate, here above the input rate (TODO 5).")
    saving = 1 - ref_cost(hit) / ref_cost(plain)
    print(f"request_cost() prices cached and uncached tokens; a cache hit makes this ticket {saving:.0%} cheaper")


# --------------------------------------------------------------------------- tenants


def ref_tenants(records):
    result = {}
    for r in records:
        tenant = (r.get("requestMetadata") or {}).get("tenant", "untagged")
        row = result.setdefault(tenant, {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost": 0.0})
        i, o = r["input"]["inputTokenCount"], r["output"]["outputTokenCount"]
        row["calls"] += 1
        row["input_tokens"] += i
        row["output_tokens"] += o
        row["cost"] += (i * RATES["input"] + o * RATES["output"]) / 1000
    return result


def same_tenants(got, want) -> str:
    if not isinstance(got, dict):
        return f"tenant_costs() returned {got!r}; it must return a dict."
    if set(got) != set(want):
        return f"tenant_costs() returned the tenants {sorted(got)}; expected {sorted(want)}."
    for tenant, row in want.items():
        mine = got[tenant]
        for key in ("calls", "input_tokens", "output_tokens", "cost"):
            if not isinstance(mine, dict) or not close(mine.get(key), row[key], 1e-9):
                return f"For {tenant}, {key} is {mine.get(key) if isinstance(mine, dict) else mine!r}; expected {row[key]}."
    return ""


def check_tenants():
    report = load("tenant_report")

    def record(tokens_in, tokens_out, metadata):
        r = {"modelId": "m", "input": {"inputTokenCount": tokens_in}, "output": {"outputTokenCount": tokens_out}}
        if metadata is not None:
            r["requestMetadata"] = metadata
        return r

    records = [record(1000, 100, {"tenant": "isp-a"}), record(3000, 300, {"tenant": "isp-a", "application": "x"}),
               record(500, 50, {"tenant": "isp-b"}), record(2000, 200, None), record(700, 70, {"application": "x"})]
    try:
        got = report.tenant_costs(records, dict(RATES))
    except Exception:  # noqa: BLE001
        fail(f"tenant_costs() raised an error:\n{traceback.format_exc(limit=3)}")
    problem = same_tenants(got, ref_tenants(records))
    if problem and isinstance(got, dict) and not got:
        fail("tenant_costs() returned no tenants (TODO 6).")
    if problem and "untagged" not in got and isinstance(got, dict):
        problem += (" Records without request metadata, or without a tenant in it, count as \"untagged\": "
                    "request metadata is optional, so some usage always arrives without it.")
    expect(not problem, problem + " (TODO 6)")

    path = workspace() / "invocation-logs.jsonl"
    expect(path.is_file(), "invocation-logs.jsonl is missing from the workspace.")
    sample = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    problem = same_tenants(report.tenant_costs(sample, dict(RATES)), ref_tenants(sample))
    expect(not problem, f"On invocation-logs.jsonl: {problem}")
    print("tenant_costs() splits calls, tokens and cost by tenant, with untagged usage on its own line")


# --------------------------------------------------------------------------- end to end


def check_run():
    result = subprocess.run([sys.executable, "assistant.py"], cwd=workspace(), capture_output=True, text=True,
                            timeout=300)
    output = (result.stdout + result.stderr).strip()
    expect(result.returncode == 0, "python assistant.py failed:\n" + "\n".join(output.splitlines()[-12:]))
    tickets = len(json.loads((workspace() / "tickets.json").read_text()))
    # The emulator's stub answers name the model they were sent to; real answers don't.
    models = set(re.findall(r"stub response for model=(\S+)", output))
    expect(all(":application-inference-profile/" in model for model in models),
           f"The tickets went to {sorted(models)} instead of the {APPLICATION} application inference profile (TODO 3).")
    metrics = aws("cloudwatch").list_metrics(Namespace=NAMESPACE, Dimensions=[{"Name": "Application", "Value": APPLICATION}])
    names = {m["MetricName"] for m in metrics["Metrics"]}
    wanted = {"Requests", "InputTokens", "OutputTokens", "CacheReadInputTokens", "EstimatedCost", "Retries"}
    expect(wanted <= names, f"CloudWatch is missing the metrics {sorted(wanted - names)} in {NAMESPACE}.")
    now = time.time()
    stats = aws("cloudwatch").get_metric_statistics(
        Namespace=NAMESPACE, MetricName="Requests", Dimensions=[{"Name": "Application", "Value": APPLICATION}],
        StartTime=now - 900, EndTime=now + 60, Period=60, Statistics=["Sum"])
    total = sum(point["Sum"] for point in stats["Datapoints"])
    expect(total >= tickets, f"CloudWatch counted {total:.0f} requests in the last 15 minutes; expected at least {tickets}.")
    route = " through the profile" if models else ""
    print(f"assistant.py answered {tickets} tickets{route} and published its usage to {NAMESPACE}")


checks = {"profile": check_profile, "budget": check_budget, "request": check_request, "retries": check_retries,
          "cost": check_cost, "tenants": check_tenants, "run": check_run}
if step not in checks:
    fail(f"Unknown check {step!r}; use one of {', '.join(checks)}")
checks[step]()
