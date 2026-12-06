# Your first resource

This is a **worked example**: most of the code is written for you. Read `providers.tf`, then
`main.tf`, and complete the two **TODO**s.

1. Click **Init**. Terraform downloads the AWS provider (the first time takes a minute).
2. Click **Plan**. Before you read the output, predict: how many resources will be added?
3. Click **Apply**, then **Run checks**.

The provider is configured for the local AWS emulator, so you can create and delete freely.

**Explore:** change a tag, plan again, and notice the `~` (update in place) instead of `+`.
Then run `terraform state list` and `terraform output`.
