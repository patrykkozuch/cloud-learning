"""Checks for the ephemeral secrets lab. Usage: check.py no-secret|write-only|in-sync|rotated"""

import json
import subprocess
import sys
from collections.abc import Iterator

from cloudlearn.checks import aws, expect, terraform_resources, workspace

SECRET = "ephemeral-lab/db-password"
PARAMETER = "/ephemeral-lab/db-password"


def stored_password() -> str:
    sm = aws("secretsmanager")
    try:
        return sm.get_secret_value(SecretId=SECRET)["SecretString"]
    except sm.exceptions.ResourceNotFoundException:
        expect(False, f"Secret {SECRET} not found or has no value. Did you run Apply?")
    return ""


def strings(value: object) -> Iterator[str]:
    """Every string anywhere in a parsed JSON document."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def values(resource_type: str) -> dict:
    found = terraform_resources(resource_type)
    expect(found, f"There is no {resource_type} in the state. Did you run Apply?")
    return found[0]["values"]


step = sys.argv[1]

if step == "no-secret":
    password = stored_password()
    raw = subprocess.run(["terraform", "state", "pull"], cwd=workspace(), capture_output=True, text=True,
                         timeout=120).stdout
    expect(raw.strip(), "The state is empty. Did you run Apply?")
    expect(not terraform_resources("random_password"), "The state still holds a random_password resource, and with "
           "it the password in plain text. Make it an `ephemeral \"random_password\"` block.")
    # Compare decoded JSON strings: the raw text may escape characters such as & as \u0026.
    leaks = [text for text in strings(json.loads(raw)) if password in text]
    expect(not leaks, f"The password stored in Secrets Manager appears {len(leaks)} time(s) in plain text in the "
           "state. Use the write-only arguments secret_string_wo and value_wo instead of secret_string and value.")
    print("The password is in Secrets Manager, and nowhere in the state")

elif step == "write-only":
    secret = values("aws_secretsmanager_secret_version")
    expect(secret.get("secret_string_wo_version"), "aws_secretsmanager_secret_version does not set "
           "secret_string_wo_version. Set secret_string_wo and secret_string_wo_version = 1.")
    expect(not secret.get("secret_string"), "aws_secretsmanager_secret_version still sets secret_string, which is "
           "stored in the state.")
    parameter = values("aws_ssm_parameter")
    expect(parameter.get("value_wo_version"), "aws_ssm_parameter does not set value_wo_version. Set value_wo and "
           "value_wo_version = 1.")
    print("Both resources receive the password through write-only arguments")

elif step == "in-sync":
    password = stored_password()
    try:
        parameter = aws("ssm").get_parameter(Name=PARAMETER, WithDecryption=True)["Parameter"]
    except Exception:  # noqa: BLE001 - any failure means the parameter is missing
        parameter = {}
    expect(parameter, f"Parameter {PARAMETER} not found. Did you run Apply?")
    expect(parameter.get("Type") == "SecureString", f"{PARAMETER} is a {parameter.get('Type')}; keep it a SecureString.")
    expect(parameter.get("Value") == password, f"{PARAMETER} holds a different password from Secrets Manager. Set "
           "value_wo from the ephemeral aws_secretsmanager_secret_version, and bump value_wo_version together with "
           "secret_string_wo_version.")
    expect(len(password) == 24, f"The password has {len(password)} characters; the configuration asks for 24.")
    print("Parameter Store and Secrets Manager hold the same 24-character password")

elif step == "rotated":
    secret = values("aws_secretsmanager_secret_version")
    parameter = values("aws_ssm_parameter")
    versions = (secret.get("secret_string_wo_version"), parameter.get("value_wo_version"))
    expect(all(versions), "The resources don't use write-only arguments yet, so there is nothing to rotate.")
    expect(all(v >= 2 for v in versions), f"The write-only versions are {versions[0]} and {versions[1]}. Rotate "
           "the password: bump both to 2 and apply.")
    ids = aws("secretsmanager").list_secret_version_ids(SecretId=SECRET).get("Versions", [])
    expect(len(ids) >= 2, f"Secrets Manager has {len(ids)} version(s) of the secret; a rotation adds one.")
    print(f"The password was rotated: the write-only versions are {versions[0]} and {versions[1]}")
