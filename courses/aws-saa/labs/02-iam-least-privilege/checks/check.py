"""Checks for the least-privilege lab. Usage: check.py trust|permissions"""

import json
import sys
from urllib.parse import unquote

from cloudlearn.checks import aws, expect, fail

ROLE = "report-reader"
BUCKET_ARN = "arn:aws:s3:::reports-bucket"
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
    fail(f"Role {ROLE!r} does not exist. Did you run Apply?")

if sys.argv[1] == "trust":
    statements = as_list(document(role["AssumeRolePolicyDocument"]).get("Statement", []))
    services = set()
    for st in statements:
        if st.get("Effect") != "Allow":
            continue
        principal = st.get("Principal", {})
        expect(principal != "*" and "AWS" not in principal,
               "The trust policy lets other AWS principals assume the role; allow only the Lambda service")
        services.update(as_list(principal.get("Service", [])))
    expect(services, "The trust policy has no Service principal. Add a principals block for Lambda.")
    expect(services == {"lambda.amazonaws.com"}, f"Trusted services are {sorted(services)}; expected only lambda.amazonaws.com")
    print("Only lambda.amazonaws.com can assume the role")
    sys.exit(0)

# Collect every Allow statement from the role's inline and attached managed policies.
allowed = []
for name in iam.list_role_policies(RoleName=ROLE).get("PolicyNames", []):
    allowed += as_list(document(iam.get_role_policy(RoleName=ROLE, PolicyName=name)["PolicyDocument"]).get("Statement", []))
for attached in iam.list_attached_role_policies(RoleName=ROLE).get("AttachedPolicies", []):
    policy = iam.get_policy(PolicyArn=attached["PolicyArn"])["Policy"]
    version = iam.get_policy_version(PolicyArn=policy["Arn"], VersionId=policy["DefaultVersionId"])
    allowed += as_list(document(version["PolicyVersion"]["Document"]).get("Statement", []))
expect(allowed, "The role has no permission policies. Attach the policy document to the role (step 3).")

granted = set()
for st in allowed:
    if st.get("Effect") != "Allow":
        continue
    expect("NotAction" not in st and "NotResource" not in st, "Avoid NotAction/NotResource: they grant more than they seem to")
    for action in as_list(st.get("Action", [])):
        for resource in as_list(st.get("Resource", [])):
            expect("*" not in action, f"Action {action!r} uses a wildcard; list the exact actions instead")
            expect(resource != "*", f"{action} is allowed on every resource (\"*\"); scope it to the bucket")
            granted.add((action.lower(), resource))

missing = WANTED - granted
extra = granted - WANTED
expect(not missing, "Missing: " + ", ".join(f"{a} on {r}" for a, r in sorted(missing)))
expect(not extra, "More than needed: " + ", ".join(f"{a} on {r}" for a, r in sorted(extra)))
print("The role can list reports-bucket and read its objects — nothing else")
