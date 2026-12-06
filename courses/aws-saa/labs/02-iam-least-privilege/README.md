# A least-privilege IAM role

A Lambda function will read report files from `reports-bucket`. Give it a role that can do
exactly that: **list the bucket and read its objects — nothing else**.

`main.tf` has the structure; fill in the gaps marked **TODO**:

1. **Trust policy** — only the Lambda service (`lambda.amazonaws.com`) may assume the role.
2. **Permission policy** — `s3:ListBucket` on the bucket, `s3:GetObject` on its objects.
3. **Attach** the permission policy to the role.

Then **Init**, **Apply** and **Run checks**. Use <kbd>Ctrl</kbd>+<kbd>Space</kbd> in the editor
to see which arguments a block accepts.

:::tip Why not `s3:*`?
Broad permissions turn a small bug or a leaked credential into a data breach. Least privilege
limits the blast radius — and the exam loves asking for it.
:::

**Explore:** run `aws iam get-role-policy --role-name report-reader --policy-name read-reports`
to see the JSON Terraform generated.
