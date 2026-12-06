"""Checks for the module challenge. Usage: check.py modules|buckets|outputs"""

import sys

from cloudlearn.checks import aws, expect, terraform_output, terraform_resources

BUCKETS = {"logs": "challenge-logs", "assets": "challenge-assets"}
step = sys.argv[1]

if step == "modules":
    buckets = {r["address"]: r["values"].get("bucket") for r in terraform_resources("aws_s3_bucket")}
    expect(buckets, "No buckets in the state yet. Did you run Apply?")
    for module, name in BUCKETS.items():
        found = [a for a, b in buckets.items() if b == name]
        expect(found, f"Bucket {name!r} is not in the state")
        expect(found[0].startswith(f"module.{module}."),
               f"{name} is managed by {found[0]}; create it through `module \"{module}\"` instead")
    print("Both buckets are created by module calls")

elif step == "buckets":
    s3 = aws("s3")
    existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
    for name in BUCKETS.values():
        expect(name in existing, f"Bucket {name!r} not found. Did you run Apply?")
        status = s3.get_bucket_versioning(Bucket=name).get("Status")
        expect(status == "Enabled", f"Versioning on {name} is {status or 'not set'}; expected Enabled")
        try:
            config = s3.get_public_access_block(Bucket=name)["PublicAccessBlockConfiguration"]
        except s3.exceptions.ClientError:
            config = {}
        off = [k for k in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")
               if not config.get(k)]
        expect(not off, f"{name}: these public access settings are off: {', '.join(off)}")
    print("Both buckets are versioned and block public access")

elif step == "outputs":
    arns = terraform_output("bucket_arns")
    expect(isinstance(arns, dict), f"bucket_arns should be a map, got {type(arns).__name__}")
    for module, name in BUCKETS.items():
        expect(arns.get(module) == f"arn:aws:s3:::{name}",
               f"bucket_arns[{module!r}] is {arns.get(module)!r}; expected arn:aws:s3:::{name}")
    print("bucket_arns lists both ARNs")
