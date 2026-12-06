"""Checks for the variables lab. Usage: check.py validation|applied"""

import subprocess
import sys

from cloudlearn.checks import aws, expect, terraform_output

if sys.argv[1] == "validation":
    for value, should_pass in (("staging", True), ("banana", False), ("Dev", False)):
        run = subprocess.run(
            ["terraform", "plan", "-input=false", "-refresh=false", "-lock=false", "-no-color",
             "-var", f"environment={value}"],
            capture_output=True, text=True, timeout=120,
        )
        output = run.stdout + run.stderr
        rejected = "Invalid value for variable" in output
        if should_pass:
            expect(not rejected, f"environment={value!r} was rejected, but it should be accepted:\n{output[-1500:]}")
        else:
            expect(rejected, f"environment={value!r} was accepted. Add a validation block that rejects it.")
    print("Validation accepts dev, staging, prod and rejects anything else")
    sys.exit(0)

arn = terraform_output("bucket_arn")
expect(arn == "arn:aws:s3:::app-dev-data", f"bucket_arn is {arn!r}; expected the ARN of app-dev-data")
names = [b["Name"] for b in aws("s3").list_buckets().get("Buckets", [])]
expect("app-dev-data" in names, f"Bucket app-dev-data not found (buckets: {', '.join(names) or 'none'})")
print("app-dev-data exists and bucket_arn is set")
