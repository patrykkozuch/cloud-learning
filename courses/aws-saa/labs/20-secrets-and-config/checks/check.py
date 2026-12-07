"""Checks for the secrets and configuration lab.

Usage: check.py key|secret|replica|state|parameters|app-role
"""

import fnmatch
import json
import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail, terraform_state

ALIAS = "alias/saa-orders"
SECRET = "saa-orders/db"
ROLE = "saa-orders-app"
PREFIX = "/saa/orders"
OLD_PASSWORD = "Orders-2019-Launch!"
OLD_SESSION_KEY = "change-me-please"
DR_REGION = "us-west-2"

kms = aws("kms")
secrets = aws("secretsmanager")
ssm = aws("ssm")


def as_list(value):
    return value if isinstance(value, list) else [value]


def code(exc):
    return exc.response.get("Error", {}).get("Code", "")


def orders_key():
    for page in kms.get_paginator("list_aliases").paginate():
        for alias in page["Aliases"]:
            if alias["AliasName"] == ALIAS and alias.get("TargetKeyId"):
                return kms.describe_key(KeyId=alias["TargetKeyId"])["KeyMetadata"]
    fail(f"The KMS alias {ALIAS} does not exist. Run Apply and fix any errors it reports.")


def same_key(reference, key, client=kms):
    """True when reference (a key ID, key ARN or alias) names the key described by key."""
    if not reference:
        return False
    try:
        return client.describe_key(KeyId=reference)["KeyMetadata"]["KeyId"] == key["KeyId"]
    except ClientError:
        return False


def secret():
    try:
        return secrets.describe_secret(SecretId=SECRET)
    except ClientError as exc:
        if code(exc) == "ResourceNotFoundException":
            fail(f"There is no secret named {SECRET}. Run Apply and fix any errors it reports.")
        raise


def secret_value():
    try:
        value = secrets.get_secret_value(SecretId=SECRET)["SecretString"]
    except ClientError as exc:
        if code(exc) == "ResourceNotFoundException":
            fail(f"The secret {SECRET} has no value. Add an aws_secretsmanager_secret_version.")
        raise
    try:
        data = json.loads(value)
    except ValueError:
        data = None
    expect(isinstance(data, dict) and data.get("username") and data.get("password"), f"The value of {SECRET} must "
           "be JSON with a username and a password.")
    return data


def parameter(name, decrypt=False):
    try:
        return ssm.get_parameter(Name=name, WithDecryption=decrypt)["Parameter"]
    except ClientError as exc:
        if code(exc) == "ParameterNotFound":
            return None
        raise


def described_parameters():
    found = {}
    for page in ssm.get_paginator("describe_parameters").paginate():
        for item in page["Parameters"]:
            if item["Name"].startswith(PREFIX + "/"):
                found[item["Name"]] = item
    return found


def role_statements():
    iam = aws("iam")
    statements = []
    try:
        for name in iam.list_role_policies(RoleName=ROLE)["PolicyNames"]:
            document = iam.get_role_policy(RoleName=ROLE, PolicyName=name)["PolicyDocument"]
            document = json.loads(document) if isinstance(document, str) else document
            statements += as_list(document.get("Statement", []))
        for attached in iam.list_attached_role_policies(RoleName=ROLE)["AttachedPolicies"]:
            policy = iam.get_policy(PolicyArn=attached["PolicyArn"])["Policy"]
            version = iam.get_policy_version(PolicyArn=attached["PolicyArn"], VersionId=policy["DefaultVersionId"])
            document = version["PolicyVersion"]["Document"]
            document = json.loads(document) if isinstance(document, str) else document
            statements += as_list(document.get("Statement", []))
    except ClientError:
        fail(f"Cannot read the policies of the role {ROLE}. Run Apply and fix any errors it reports.")
    return statements


def condition_holds(condition, context):
    """Evaluate a policy Condition against request context keys; unknown keys are assumed to match."""
    for operator, entries in condition.items():
        base = operator.split(":")[-1]
        if_exists = base.endswith("IfExists")
        base = base.removesuffix("IfExists")
        for key, expected in entries.items():
            if key.lower() not in context:
                continue
            actual = context[key.lower()]
            if actual is None:
                if if_exists or base == "Null":
                    continue
                return False
            if base in ("StringEquals", "ArnEquals"):
                ok = actual in as_list(expected)
            elif base in ("StringLike", "ArnLike"):
                ok = any(fnmatch.fnmatchcase(actual, pattern) for pattern in as_list(expected))
            elif base in ("StringNotEquals", "ArnNotEquals"):
                ok = actual not in as_list(expected)
            else:
                ok = True
            if not ok:
                return False
    return True


def allowed(statements, action, resource, context=None):
    context = {k.lower(): v for k, v in (context or {}).items()}

    def matches(patterns, value):
        return any(fnmatch.fnmatchcase(value.lower(), p.lower()) for p in as_list(patterns))

    decision = False
    for st in statements:
        if not matches(st.get("Action", []), action) or not matches(st.get("Resource", []), resource):
            continue
        if not condition_holds(st.get("Condition", {}), context):
            continue
        if st.get("Effect") == "Deny":
            return False
        decision = True
    return decision


step = sys.argv[1]

if step == "key":
    key = orders_key()
    expect(key["KeyManager"] == "CUSTOMER", f"{ALIAS} points to an AWS managed key. Create your own (customer "
           "managed) key, whose key policy you control.")
    expect(key.get("KeyState") == "Enabled", f"The key is {key.get('KeyState')}; it must be enabled.")
    expect(key.get("KeySpec", "SYMMETRIC_DEFAULT") == "SYMMETRIC_DEFAULT", "Secrets Manager and Parameter Store "
           "need a symmetric encryption key (SYMMETRIC_DEFAULT).")
    expect(kms.get_key_rotation_status(KeyId=key["KeyId"])["KeyRotationEnabled"], "Automatic rotation is off. Set "
           "enable_key_rotation = true, so that KMS creates new key material every year.")
    policy = json.loads(kms.get_key_policy(KeyId=key["KeyId"], PolicyName="default")["Policy"])
    account = key["Arn"].split(":")[4]
    for statement in as_list(policy.get("Statement", [])):
        principal = statement.get("Principal")
        aws_principals = as_list(principal.get("AWS", [])) if isinstance(principal, dict) else []
        expect(not (statement.get("Effect") == "Allow" and (principal == "*" or "*" in aws_principals)
                    and not statement.get("Condition")),
               "The key policy lets anyone use the key. Remove that statement.")
    roots = {f"arn:aws:iam::{account}:root", account}
    expect(any(statement.get("Effect") == "Allow" and isinstance(statement.get("Principal"), dict)
               and roots & set(as_list(statement["Principal"].get("AWS", [])))
               for statement in as_list(policy.get("Statement", []))),
           "The key policy doesn't allow the account itself, so IAM policies can't grant access to the key — not "
           "even to administrators. Allow arn:aws:iam::<account>:root.")
    print(f"{ALIAS} is a customer managed key with automatic rotation, administered through IAM")

elif step == "secret":
    description = secret()
    key = orders_key()
    expect(same_key(description.get("KmsKeyId"), key), f"{SECRET} is encrypted with the default "
           "aws/secretsmanager key. Set kms_key_id to the order service's key, so that its key policy controls who "
           "can decrypt the secret.")
    data = secret_value()
    expect(data["password"] != OLD_PASSWORD, "The secret holds the old password, which is in Git history and the "
           "Terraform state. Generate a new one with the ephemeral aws_secretsmanager_random_password resource.")
    expect(len(data["password"]) >= 24, f"The password has {len(data['password'])} characters. Generate at least "
           "24.")
    print(f"{SECRET} holds a generated password, encrypted with {ALIAS}")

elif step == "replica":
    key = orders_key()
    config = key.get("MultiRegionConfiguration", {})
    expect(key.get("MultiRegion") and config.get("MultiRegionKeyType") == "PRIMARY", f"{ALIAS} is a single-Region "
           "key, which can't be copied to us-west-2. Create it with multi_region = true (this replaces the key).")
    expect(DR_REGION in [r["Region"] for r in config.get("ReplicaKeys", [])], "The key has no replica in us-west-2. "
           "Add an aws_kms_replica_key with provider = aws.dr.")
    status = {r["Region"]: r for r in secret().get("ReplicationStatus", [])}
    expect(DR_REGION in status, f"{SECRET} isn't replicated to us-west-2, so the recovery Region couldn't read the "
           "database password if us-east-1 were unavailable. Add a replica block to the secret.")
    replica = status[DR_REGION]
    expect(replica.get("Status") == "InSync", f"Replication to us-west-2 is {replica.get('Status')}: "
           f"{replica.get('StatusMessage', '')}")
    expect(same_key(replica.get("KmsKeyId"), key, aws("kms", region_name=DR_REGION)), "The copy in us-west-2 is "
           "encrypted with the default aws/secretsmanager key there. Use the replica of the order service's key "
           "(aws_kms_replica_key.orders_dr.arn).")
    print(f"{SECRET} and its key are replicated to us-west-2")

elif step == "state":
    state = json.dumps(terraform_state())
    exposed = []
    try:
        password = json.loads(secrets.get_secret_value(SecretId=SECRET)["SecretString"])["password"]
    except (ClientError, ValueError, KeyError, TypeError):
        password = None
    if OLD_PASSWORD in state or (password and password in state):
        exposed.append("database password")
    session = parameter(PREFIX + "/session-key", decrypt=True)
    if session and session["Value"] in state:
        exposed.append("session key")
    expect(not exposed, f"The {' and the '.join(exposed)} {'is' if len(exposed) == 1 else 'are'} stored in plain "
           "text in the Terraform state, where anyone who can read the state can see "
           f"{'it' if len(exposed) == 1 else 'them'}. Generate values with an ephemeral resource and write them "
           "with write-only arguments (secret_string_wo, value_wo).")
    expect(password, f"Create the secret {SECRET} first (see the checks above).")
    print("Neither secret appears in the Terraform state")

elif step == "parameters":
    expect(parameter(PREFIX + "/db-password") is None, f"The plain-text parameter {PREFIX}/db-password still "
           "exists. Delete it: the password now lives in Secrets Manager.")
    described = described_parameters()
    session = described.get(PREFIX + "/session-key")
    expect(session, f"There is no {PREFIX}/session-key parameter.")
    expect(session["Type"] == "SecureString", f"{PREFIX}/session-key is a plain {session['Type']} parameter, which "
           "anyone who can read parameters sees in clear text. Make it a SecureString.")
    expect(same_key(session.get("KeyId"), orders_key()), f"{PREFIX}/session-key is encrypted with the default "
           "aws/ssm key. "
           "Set key_id to the order service's key.")
    value = parameter(PREFIX + "/session-key", decrypt=True)["Value"]
    expect(value != OLD_SESSION_KEY and len(value) >= 32, "The session key is still the old value, or shorter than "
           "32 characters. Generate a new one.")
    for name, item in sorted(described.items()):
        expect(item["Type"] == "SecureString" or not any(w in name.lower() for w in ("password", "secret", "key")),
               f"{name} looks like a secret but is a plain {item['Type']} parameter.")
    print(f"The session key is a SecureString encrypted with {ALIAS}; other settings stay String parameters")

elif step == "app-role":
    statements = role_statements()
    account = aws("sts").get_caller_identity()["Account"]
    path = f"arn:aws:ssm:us-east-1:{account}:parameter{PREFIX}"
    via = {"kms:ViaService": "secretsmanager.us-east-1.amazonaws.com"}
    expect(not allowed(statements, "secretsmanager:GetSecretValue",
                       f"arn:aws:secretsmanager:us-east-1:{account}:secret:saa-payments/api-AbC123"),
           "The role can read every secret in the account. Limit secretsmanager:GetSecretValue to the ARN of "
           f"{SECRET}.")
    expect(not allowed(statements, "ssm:GetParameter", f"arn:aws:ssm:us-east-1:{account}:parameter/saa/payments/key"),
           f"The role can read every parameter in the account. Limit it to {PREFIX} and the parameters under it.")
    expect(not allowed(statements, "kms:Decrypt", f"arn:aws:kms:us-east-1:{account}:key/1234abcd-12ab-34cd-56ef-"
                       "1234567890ab", via), "The role can decrypt with every KMS key in the account. Limit "
           "kms:Decrypt to the order service's key.")
    key = orders_key()
    secret_arn = secret()["ARN"]
    for action in ("secretsmanager:PutSecretValue", "secretsmanager:DeleteSecret"):
        expect(not allowed(statements, action, secret_arn), f"The role can call {action}: the service only needs to "
               "read its configuration, not change or delete it.")
    expect(not allowed(statements, "kms:Decrypt", key["Arn"], {"kms:ViaService": None}), "The role can call "
           "kms:Decrypt on the key directly, so stolen credentials could decrypt anything encrypted with it. Add a "
           "condition on kms:ViaService that allows only secretsmanager.us-east-1.amazonaws.com and "
           "ssm.us-east-1.amazonaws.com.")
    expect(allowed(statements, "secretsmanager:GetSecretValue", secret_arn), f"The role can't read {SECRET}. Allow "
           "secretsmanager:GetSecretValue on the secret's ARN.")
    expect(allowed(statements, "ssm:GetParametersByPath", path)
           and allowed(statements, "ssm:GetParameter", f"{path}/session-key"), f"The role can't read the "
           f"parameters under {PREFIX}. Allow ssm:GetParameter, GetParameters and GetParametersByPath on {PREFIX} "
           f"and {PREFIX}/*.")
    expect(allowed(statements, "kms:Decrypt", key["Arn"], via), "The role can't decrypt with the order service's "
           "key through Secrets Manager. Allow kms:Decrypt on the key's ARN.")
    print(f"{ROLE} can read only its own secret and parameters, and decrypt them only through those services")

else:
    fail(f"Unknown step {step}")
