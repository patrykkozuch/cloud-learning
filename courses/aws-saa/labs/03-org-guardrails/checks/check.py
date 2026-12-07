"""Checks for the organization guardrails lab.

Usage: check.py organization|ous|deny-leave|protect-security|eu-only|sandbox

The emulator stores SCPs but does not enforce them, so these checks evaluate the attached SCPs
the way AWS would (deny-list strategy: FullAWSAccess everywhere, plus your Deny statements).
"""

import json
import sys
from fnmatch import fnmatchcase

from cloudlearn.checks import aws, expect, fail

org = aws("organizations")


def as_list(value):
    return value if isinstance(value, list) else [value]


try:
    organization = org.describe_organization()["Organization"]
except Exception:  # noqa: BLE001 - any error means there is no organization yet
    fail("There is no organization yet. Did you run **Apply**?")

root = org.list_roots()["Roots"][0]


def children(parent_id):
    ous = []
    token = None
    while True:
        kwargs = {"ParentId": parent_id, **({"NextToken": token} if token else {})}
        page = org.list_organizational_units_for_parent(**kwargs)
        ous += page.get("OrganizationalUnits", [])
        token = page.get("NextToken")
        if not token:
            return {ou["Name"]: ou["Id"] for ou in ous}


top = children(root["Id"])


def ou_id(*path):
    node, parent = None, root["Id"]
    for name in path:
        names = children(parent)
        expect(name in names, f"OU {'/'.join(path[:path.index(name) + 1])!r} not found. OUs under it: {sorted(names) or 'none'}")
        node = parent = names[name]
    return node


def attached(target_id):
    """Documents of the SCPs attached directly to a target."""
    docs = []
    page = org.list_policies_for_target(TargetId=target_id, Filter="SERVICE_CONTROL_POLICY")
    for summary in page.get("Policies", []):
        content = org.describe_policy(PolicyId=summary["Id"])["Policy"]["Content"]
        docs.append((summary["Name"], json.loads(content)))
    return docs


def matches(patterns, value, case_sensitive=False):
    if not case_sensitive:
        value = value.lower()
        patterns = [p.lower() for p in patterns]
    return any(fnmatchcase(value, p) for p in patterns)


def condition_holds(condition, context):
    for operator, keys in (condition or {}).items():
        for key, wanted in keys.items():
            wanted = [str(w) for w in as_list(wanted)]
            actual = context.get(key)
            if operator == "StringEquals":
                ok = actual is not None and actual in wanted
            elif operator == "StringNotEquals":
                ok = actual is None or actual not in wanted
            elif operator == "StringLike":
                ok = actual is not None and matches(wanted, actual, case_sensitive=True)
            elif operator == "StringNotLike":
                ok = actual is None or not matches(wanted, actual, case_sensitive=True)
            else:
                fail(f"This lab's checks do not understand the condition operator {operator!r}; use StringEquals/StringNotEquals/StringLike/StringNotLike.")
            if not ok:
                return False
    return True


def denied_by(path, action, resource="*", **context):
    """The name of the SCP on the path that denies the request, or None."""
    targets = [root["Id"]] + [ou_id(*path[: i + 1]) for i in range(len(path))]
    for target in targets:
        for name, doc in attached(target):
            for st in as_list(doc.get("Statement", [])):
                if st.get("Effect") != "Deny":
                    continue
                if "Action" in st and not matches(as_list(st["Action"]), action):
                    continue
                if "NotAction" in st and matches(as_list(st["NotAction"]), action):
                    continue
                if "Resource" in st and not matches(as_list(st["Resource"]), resource, case_sensitive=True):
                    continue
                if "NotResource" in st and matches(as_list(st["NotResource"]), resource, case_sensitive=True):
                    continue
                if condition_holds(st.get("Condition"), context):
                    return name
    return None


def existing_paths():
    """Every OU path that exists: the top-level OUs, plus the OUs inside Workloads."""
    paths = [(name,) for name in sorted(top)]
    if "Workloads" in top:
        paths += [("Workloads", name) for name in sorted(children(top["Workloads"]))]
    return paths


def instance_arn(region):
    return f"arn:aws:ec2:{region}:111111111111:instance/*"


step = sys.argv[1]

if step == "organization":
    expect(organization.get("FeatureSet") == "ALL", f"Feature set is {organization.get('FeatureSet')}; policies need ALL.")
    types = {t["Type"]: t["Status"] for t in root.get("PolicyTypes", [])}
    expect(types.get("SERVICE_CONTROL_POLICY") == "ENABLED", "Service control policies are not enabled on the root.")
    print("All features and SCPs are enabled")

elif step == "ous":
    for name in ("Security", "Workloads", "Sandbox"):
        expect(name in top, f"OU {name!r} not found under the root. Found: {sorted(top) or 'none'}")
    inner = children(top["Workloads"])
    for name in ("Prod", "NonProd"):
        expect(name in inner, f"OU {name!r} not found inside Workloads. Found: {sorted(inner) or 'none'}")
    for name in ("Prod", "NonProd"):
        expect(name not in top, f"{name} sits directly under the root; move it inside Workloads.")
    print("Root → Security, Workloads (Prod, NonProd), Sandbox")

elif step == "deny-leave":
    for path in existing_paths():
        expect(denied_by(path, "organizations:LeaveOrganization"),
               f"An account in {'/'.join(path)} could leave the organization. Attach deny-leave-organization to the root.")
    print("Every account is denied organizations:LeaveOrganization")

elif step == "protect-security":
    actions = ["cloudtrail:StopLogging", "cloudtrail:DeleteTrail", "guardduty:DeleteDetector",
               "config:StopConfigurationRecorder"]
    for path in existing_paths():
        for action in actions:
            expect(denied_by(path, action, **{"aws:RequestedRegion": "eu-west-1"}),
                   f"{action} is not denied for accounts in {'/'.join(path)}.")
    print("CloudTrail, GuardDuty and Config are protected in every OU")

elif step == "eu-only":
    ctx = {"aws:RequestedRegion": "us-east-1"}
    expect("Workloads" in top, "OU 'Workloads' not found under the root.")
    for path in [p for p in existing_paths() if p[0] == "Workloads"]:
        expect(denied_by(path, "ec2:RunInstances", instance_arn("us-east-1"), **ctx, **{"ec2:InstanceType": "t3.micro"}),
               f"Accounts in {'/'.join(path)} can still launch instances in us-east-1.")
        expect(denied_by(path, "s3:CreateBucket", "arn:aws:s3:::example", **ctx),
               f"Accounts in {'/'.join(path)} can still create buckets in us-east-1.")
        for region in ("eu-central-1", "eu-west-1"):
            blocker = denied_by(path, "s3:CreateBucket", "arn:aws:s3:::example", **{"aws:RequestedRegion": region})
            expect(not blocker, f"{blocker} also blocks {region} for {'/'.join(path)}; both EU Regions must stay open.")
        for action in ("iam:CreateRole", "sts:AssumeRole", "route53:ChangeResourceRecordSets", "cloudfront:CreateInvalidation"):
            blocker = denied_by(path, action, **ctx)
            expect(not blocker, f"{blocker} blocks the global action {action}. Exempt global services with not_actions.")
    blocker = denied_by(("Security",), "s3:CreateBucket", "arn:aws:s3:::example", **ctx)
    expect(not blocker, f"{blocker} also restricts the Security OU. Attach the Region guardrail to Workloads only.")
    print("Workloads are limited to eu-central-1 and eu-west-1; global services and the Security OU are unaffected")

elif step == "sandbox":
    expect("Sandbox" in top, "OU 'Sandbox' not found under the root.")
    path = ("Sandbox",)
    for itype in ("m5.large", "p5.48xlarge", "c7g.16xlarge"):
        expect(denied_by(path, "ec2:RunInstances", instance_arn("eu-west-1"), **{"ec2:InstanceType": itype, "aws:RequestedRegion": "eu-west-1"}),
               f"Sandbox accounts can still launch {itype} instances.")
    for itype in ("t3.micro", "t4g.small"):
        blocker = denied_by(path, "ec2:RunInstances", instance_arn("eu-west-1"), **{"ec2:InstanceType": itype, "aws:RequestedRegion": "eu-west-1"})
        expect(not blocker, f"{blocker} also blocks {itype}, which sandboxes may use.")
    for other in [p for p in existing_paths() if p[0] != "Sandbox"]:
        blocker = denied_by(other, "ec2:RunInstances", instance_arn("eu-west-1"),
                            **{"ec2:InstanceType": "m5.large", "aws:RequestedRegion": "eu-west-1"})
        expect(not blocker, f"{blocker} also limits instance types in {'/'.join(other)}. Attach the sandbox guardrail to the Sandbox OU only.")
    print("Sandboxes can launch only t3 and t4g instances; other OUs are unaffected")

else:
    fail(f"unknown check {step!r}")
