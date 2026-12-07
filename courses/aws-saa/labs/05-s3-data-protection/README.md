# Lock down a bucket of patient records

A clinic is moving scanned patient records to S3. The compliance officer's requirements:

| # | Requirement | Feature |
|---|---|---|
| 1 | Records are encrypted with a key the clinic controls, and the key material is rotated | Customer managed KMS key with rotation |
| 2 | Earlier versions of a record are never lost by an overwrite | Versioning |
| 3 | Encryption with that key happens automatically, without a KMS call per object | Default SSE-KMS with an S3 Bucket Key |
| 4 | The bucket can never become public, and ACLs play no part | Block Public Access, bucket owner enforced |
| 5 | Every request uses TLS | Bucket policy on `aws:SecureTransport` |
| 6 | A record cannot be deleted for 30 days; the compliance officer may override in emergencies | Object Lock, governance mode |
| 7 | Old versions are archived after 30 days and deleted after a year | Lifecycle rule for noncurrent versions |

`main.tf` covers requirement 4 and has the skeleton of the rest. Fill in every **TODO**, then
**Init**, **Apply** and **Run checks**.

:::note About the emulator
The emulator stores these settings and enforces Object Lock, but it does not evaluate bucket
policies, and it is reached over plain HTTP. The checks read the policy back to make sure it would
deny insecure requests on AWS. Apply takes about a minute: Terraform waits until the lifecycle
rule is visible before it reports success.
:::

**Explore:**

- Upload a file and look at its encryption:
  `echo test > scan.txt && aws s3 cp scan.txt s3://saa-patient-records/` then
  `aws s3api head-object --bucket saa-patient-records --key scan.txt`. Which key encrypted it?
- Try to delete that version: `aws s3api list-object-versions --bucket saa-patient-records`,
  then `aws s3api delete-object --bucket saa-patient-records --key scan.txt --version-id <id>`.
  Now add `--bypass-governance-retention`. Who should be allowed to do that?
- Why would compliance mode make this lab hard to clean up?
