# Variables, validation and outputs

The bucket name should depend on the environment: `app-dev-data`, `app-staging-data` or
`app-prod-data`. Less is written for you this time.

1. In `variables.tf`, complete the `environment` variable: a type, a description and a
   **validation** that accepts only `dev`, `staging` or `prod`.
2. In `main.tf`, use the variable in the bucket name.
3. In `terraform.tfvars`, set the environment to `dev`.
4. Add an output `bucket_arn` (in `outputs.tf` — create the file with the **New file** button).
5. **Init**, **Plan**, **Apply**, **Run checks**.

**Explore:** run `terraform plan -var environment=test`. What happens, and at which point?
