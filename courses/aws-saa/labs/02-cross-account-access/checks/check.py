"""Checks for the cross-account access lab. Usage: check.py principal|external-id|duration|permissions|session"""

import json
import re
import sys
from urllib.parse import unquote

from cloudlearn.checks import aws, expect, fail, read_file, workspace

ROLE = "saa-audit-reader"
AUDITOR = "111122223333"
EXTERNAL_ID = "audit-7731"
BUCKET_ARN = "arn:aws:s3:::saa-audit-reports"
WANTED = {("s3:listbucket", BUCKET_ARN), ("s3:getobject", BUCKET_ARN + "/*")}

iam = aws("iam")


def as_list(value):
    return value if isinstance(value, list) else [value]


def document(raw):
    """IAM returns policy documents URL-encoded; boto3 sometimes decodes them already."""
    return json.loads(unquote(raw)) if isinstance(raw, str) else raw


try:
    role = iam.get_role(RoleName=ROLE)["Role"]
except iam.exceptions.NoSuchEntityException:
    fail(f"Role {ROLE!r} does not exist yet. Click **Run steps.sh**.")

trust = [st for st in as_list(document(role["AssumeRolePolicyDocument"]).get("Statement", []))
         if st.get("Effect") == "Allow"]
step = sys.argv[1]

if step == "principal":
    expect(trust, "The trust policy has no Allow statement.")
    for st in trust:
        principal = st.get("Principal", {})
        expect(principal != "*" and principal.get("AWS") != "*",
               "The trust policy lets any AWS principal assume the role. Name the auditor's account only.")
        expect("Service" not in principal and "Federated" not in principal,
               "Only the auditor's account should be trusted, not AWS services or identity providers.")
        accounts = {re.sub(r"^arn:aws:iam::(\d{12}):root$", r"\1", p) for p in as_list(principal.get("AWS", []))}
        expect(accounts == {AUDITOR}, f"Trusted principals are {sorted(accounts)}; expected only account {AUDITOR}.")
    print(f"Only account {AUDITOR} is trusted")

elif step == "external-id":
    for st in trust:
        condition = st.get("Condition", {})
        expect(condition, f"Statement {st.get('Sid', '')!r} has no Condition, so the auditor could be tricked into "
                          "using your role for another customer (the confused deputy problem).")
        values = []
        for operator, keys in condition.items():
            for key, value in keys.items():
                if key.lower() == "sts:externalid":
                    expect(operator in ("StringEquals", "StringLike"),
                           f"Use StringEquals for sts:ExternalId (found {operator}).")
                    values += as_list(value)
        expect(values, "The condition does not test `sts:ExternalId`.")
        expect(values == [EXTERNAL_ID], f"The trust policy expects external ID {values}; the auditor sends {EXTERNAL_ID!r}.")
    print(f"Assuming the role requires external ID {EXTERNAL_ID}")

elif step == "duration":
    seconds = role.get("MaxSessionDuration", 3600)
    expect(seconds <= 3600, f"Sessions can last {seconds // 3600} hours. Limit them to one hour (3600 seconds).")
    print("Sessions last at most one hour")

elif step == "permissions":
    statements = []
    for name in iam.list_role_policies(RoleName=ROLE).get("PolicyNames", []):
        doc = document(iam.get_role_policy(RoleName=ROLE, PolicyName=name)["PolicyDocument"])
        statements += as_list(doc.get("Statement", []))
    for attached in iam.list_attached_role_policies(RoleName=ROLE).get("AttachedPolicies", []):
        policy = iam.get_policy(PolicyArn=attached["PolicyArn"])["Policy"]
        version = iam.get_policy_version(PolicyArn=policy["Arn"], VersionId=policy["DefaultVersionId"])
        statements += as_list(document(version["PolicyVersion"]["Document"]).get("Statement", []))
    expect(statements, "The role has no permission policy. Run step 3 of `steps.sh`.")
    granted = set()
    for st in statements:
        if st.get("Effect") != "Allow":
            continue
        expect("NotAction" not in st and "NotResource" not in st, "Avoid NotAction/NotResource: they grant more than they seem to.")
        for action in as_list(st.get("Action", [])):
            for resource in as_list(st.get("Resource", [])):
                expect("*" not in action, f"Action {action!r} uses a wildcard; list the exact actions instead.")
                expect(resource != "*", f"{action} is allowed on every resource; scope it to the bucket.")
                granted.add((action.lower(), resource))
    missing = WANTED - granted
    extra = granted - WANTED
    expect(not missing, "Missing: " + ", ".join(f"{a} on {r}" for a, r in sorted(missing)))
    expect(not extra, "More than needed: " + ", ".join(f"{a} on {r}" for a, r in sorted(extra)))
    print("The role can list saa-audit-reports and read its objects — nothing else")

elif step == "session":
    expect((workspace() / "whoami.json").is_file(), "whoami.json does not exist. Run step 4 of `steps.sh`.")
    identity = json.loads(read_file("whoami.json") or "{}")
    arn = identity.get("Arn", "")
    expect(f":assumed-role/{ROLE}/" in arn, f"whoami.json shows {arn!r}, not a session of {ROLE}. Run `steps.sh` again.")
    script = "\n".join(line for line in read_file("steps.sh").splitlines() if not line.lstrip().startswith("#"))
    calls = re.findall(r"aws\s+sts\s+assume-role(?:[^\n]*\\\n)*[^\n]*", script)
    expect(calls, "`steps.sh` no longer calls `aws sts assume-role`.")
    expect(all("--external-id" in call for call in calls),
           "The auditor assumes the role without `--external-id`. On AWS that call would be denied.")
    print(f"The auditor signed in as {arn}")

else:
    fail(f"unknown check {step!r}")
