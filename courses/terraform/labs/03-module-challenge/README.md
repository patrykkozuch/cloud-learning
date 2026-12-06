# Challenge: a reusable module

No starter code this time — only requirements. Try it without hints first: getting stuck for a
while and working your way out is how this sticks.

**Module** `modules/private-bucket`:

- input variable `name` (string) — the bucket name
- creates an S3 bucket with **versioning enabled**
- **blocks all public access** (all four settings of the public access block on)
- output `arn` — the bucket's ARN

**Root module** (`main.tf`):

- calls the module twice: `module "logs"` creating `challenge-logs`, and `module "assets"`
  creating `challenge-assets`
- output `bucket_arns`: a map `{ logs = …, assets = … }` of the two ARNs

Then **Init**, **Apply** and **Run checks**.

**Explore:** run `terraform state list`. How are resources inside modules addressed?
