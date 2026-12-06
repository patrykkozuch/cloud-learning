"""The bucket named by the `bucket_name` output exists and carries the ManagedBy tag."""

from cloudlearn.checks import aws, expect, fail, terraform_output

name = terraform_output("bucket_name")
expect(name, "The output `bucket_name` is empty. Reference the bucket's name, then Apply again.")
s3 = aws("s3")
names = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
expect(name in names, f"Bucket {name!r} not found. Did you run Apply?")
try:
    tags = {t["Key"]: t["Value"] for t in s3.get_bucket_tagging(Bucket=name).get("TagSet", [])}
except s3.exceptions.ClientError:
    tags = {}
if tags.get("ManagedBy") != "terraform":
    fail(f"Tag ManagedBy is {tags.get('ManagedBy')!r}; expected 'terraform'. Tags on the bucket: {tags or 'none'}")
print(f"Bucket {name} exists with ManagedBy = terraform")
