# Import hand-made resources

Before this team used Terraform, someone created a few resources by hand: a parameter with the
database endpoint, an alerts topic with an email subscription, and two buckets full of reports.
They are in use, so you can't delete and recreate them. Instead, you **import** them: Terraform
adopts each object as it is, and manages it from then on.

The rule for this lab: every plan you apply must say
`N to import, 0 to add, 0 to change, 0 to destroy`. The checks look for evidence that nothing was
recreated or overwritten: the parameter's version number, the topic's subscription and the files
in the buckets.

1. Click **Init**, then **Create hand-made resources**. This runs `legacy.sh`, which uses the AWS
   CLI the way your colleague used the console.
2. **The parameter.** Its import block is done. Click **Plan**: besides the import, Terraform wants
   to change the parameter. Find out what AWS has:

   ```bash
   aws ssm get-parameter --name /legacy/db-host
   aws ssm list-tags-for-resource --resource-type Parameter --resource-id /legacy/db-host
   ```

   Fix the resource block until the plan shows only the import. Don't apply yet.
3. **The topic.** For `aws_sns_topic` the import ID is the topic's ARN; the "Import" section of each
   resource's documentation says what to use. Find the ARN with `aws sns list-topics`, write the
   import block, and let Terraform write the resource block:

   ```bash
   terraform plan -generate-config-out=generated.tf
   ```

   The plan fails: generated configuration is a draft. Open `generated.tf` and fix the errors,
   then remove everything you don't need. Plan again until it shows only imports, then move the
   resource block into `main.tf` and delete `generated.tf`.
4. **The buckets.** Write one import block with `for_each = local.legacy_buckets`, and a resource
   block with the same `for_each`. Check the buckets' tags with
   `aws s3api get-bucket-tagging --bucket cloudlearn-legacy-reports`.
5. Plan: `4 to import, 0 to add, 0 to change, 0 to destroy`. **Apply**, then **Run checks**.

:::warning Applied too early?
If a plan that changed something was applied, the check says how to put that resource back the
way it was so that you can import it again.
:::

**Explore:**

- Plan again after the apply. The import blocks are still in `main.tf`: what do they do now?
- Remove one bucket from the state with `terraform state rm 'aws_s3_bucket.legacy["exports"]'`,
  then plan. Compare with the old way, which writes to the state at once, with no plan to review:
  `terraform import 'aws_s3_bucket.legacy["exports"]' cloudlearn-legacy-exports`.
- Find resources nobody has imported yet (Terraform 1.14 and later). Create `search.tfquery.hcl`:

  ```hcl
  list "aws_ssm_parameter" "all" {
    provider = aws
  }
  ```

  Run `terraform query`. With `-generate-config-out=found.tf`, Terraform writes an import block
  and a resource block for every result. Notice that its import blocks use `identity` instead of
  `id`. Delete the file afterwards.
