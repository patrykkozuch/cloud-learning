"""Checks for the remote state lab. Usage: check.py bucket|backend|migrated|plan"""

import json
import subprocess
import sys

from cloudlearn.checks import aws, expect, fail, terraform_resources, workspace

BUCKET = "cloudlearn-tf-state"


def backend_config() -> dict:
    """The backend settings `terraform init` recorded in .terraform/terraform.tfstate."""
    path = workspace() / ".terraform" / "terraform.tfstate"
    expect(path.is_file(), "This working directory still uses local state. Add backend.tf, then run "
           "`terraform init -backend-config=backend.hcl` and answer yes to copy the state.")
    backend = json.loads(path.read_text()).get("backend") or {}
    expect(backend.get("type") == "s3", f"The working directory uses the {backend.get('type')!r} backend; expected s3.")
    return backend.get("config") or {}


step = sys.argv[1]

if step == "bucket":
    names = {b["Name"] for b in aws("s3").list_buckets().get("Buckets", [])}
    expect(BUCKET in names, f"Bucket {BUCKET} not found. Click Init and Apply first.")
    status = aws("s3").get_bucket_versioning(Bucket=BUCKET).get("Status")
    expect(status == "Enabled", f"Versioning on {BUCKET} is {status or 'not set'}; expected Enabled.")
    managed = {r["type"] for r in terraform_resources() if r.get("values", {}).get("bucket") == BUCKET}
    # New buckets are encrypted and private by default today, so the check looks at the code:
    # a state bucket should say so explicitly, where nobody can switch it off unnoticed.
    expect("aws_s3_bucket_server_side_encryption_configuration" in managed,
           "The configuration does not manage the bucket's encryption. Add an "
           "aws_s3_bucket_server_side_encryption_configuration and Apply.")
    expect("aws_s3_bucket_public_access_block" in managed,
           "The configuration does not block public access. Add an aws_s3_bucket_public_access_block and Apply.")
    config = aws("s3").get_public_access_block(Bucket=BUCKET)["PublicAccessBlockConfiguration"]
    off = [name for name, value in config.items() if not value]
    expect(not off, f"These public access settings are off: {', '.join(off)}")
    print(f"{BUCKET} is versioned, and the configuration manages its encryption and public access block")

elif step == "backend":
    config = backend_config()
    expect(config.get("bucket") == BUCKET, f"The backend uses the bucket {config.get('bucket')!r}; expected {BUCKET}.")
    expect(config.get("key"), "The backend has no key. Set `key` in the backend block in backend.tf.")
    expect(config.get("encrypt") is True, "The state is not encrypted. Add `encrypt = true` to backend.hcl, then run "
           "`terraform init -backend-config=backend.hcl` again (answer yes if asked).")
    expect(config.get("use_lockfile") is True, "Locking is off. Add `use_lockfile = true` to backend.hcl, then run "
           "`terraform init -backend-config=backend.hcl` again (answer yes if asked).")
    expect(not config.get("dynamodb_table"), "Remove dynamodb_table: S3-native locking replaces DynamoDB locking.")
    print(f"Backend s3: bucket {BUCKET}, key {config['key']}, encrypted, with S3-native locking")

elif step == "migrated":
    config = backend_config()
    s3 = aws("s3")
    try:
        state = json.loads(s3.get_object(Bucket=config["bucket"], Key=config["key"])["Body"].read())
    except s3.exceptions.NoSuchKey:
        fail(f"There is no state at s3://{config['bucket']}/{config['key']} yet. Run "
             "`terraform init -backend-config=backend.hcl` and answer yes to copy the existing state.")
    buckets = [r for r in state.get("resources", []) if r.get("type") == "aws_s3_bucket"]
    expect(buckets, "The state in S3 does not contain the bucket. Did you answer no when init asked to copy the "
           "existing state? Run `terraform init -backend-config=backend.hcl -migrate-state` and answer yes.")
    local = workspace() / "terraform.tfstate"
    if local.is_file() and local.stat().st_size:
        expect(not json.loads(local.read_text()).get("resources"),
               "terraform.tfstate in the workspace still holds resources; the state was not migrated.")
    print(f"The state is in s3://{config['bucket']}/{config['key']} with {len(state['resources'])} resources")

elif step == "plan":
    backend_config()
    run = subprocess.run(["terraform", "plan", "-detailed-exitcode", "-input=false", "-no-color", "-lock-timeout=60s"],
                         cwd=workspace(), capture_output=True, text=True, timeout=300)
    output = (run.stdout + run.stderr).strip()
    if run.returncode == 2:
        fail("Terraform read the remote state but still plans changes, so the state and the bucket disagree:\n"
             + output[-1500:])
    expect(run.returncode == 0, f"terraform plan failed:\n{output[-1500:]}")
    print("terraform plan reads the state from S3 and finds nothing to change")
