# Move state into S3

So far every lab kept its state in `terraform.tfstate` inside the workspace. A team needs one
shared, locked and versioned copy. In this lab you create the S3 bucket for it, then move this
configuration's own state into that bucket: the bootstrap from the lesson.

## Step 1: the bucket, with local state

1. In `main.tf`, add the encryption configuration and the public access block. Versioning is
   already there.
2. **Init** and **Apply**. Run `ls`: the state is still in the local `terraform.tfstate`.

## Step 2: migrate the state

3. In `backend.hcl`, add the two missing settings: encryption and the lock file.
4. Click **New file** and create `backend.tf` with a `terraform` block that holds a
   `backend "s3"` block. Set only `key = "bootstrap/terraform.tfstate"`. Everything else comes
   from `backend.hcl`, because a backend block cannot use variables.
5. Click **Plan**. Terraform refuses: the backend has changed, so it must be initialised again.
6. Click **Init with backend** (`terraform init -backend-config=backend.hcl`). Terraform finds
   the local state and asks whether to copy it into S3. Type `yes`.
7. Run `ls -l` again. `terraform.tfstate` is now empty, and `terraform.tfstate.backup` holds the
   old copy. Click **Run checks**.

From now on, a plain **Init** keeps using the settings saved in `.terraform/`. A teammate with a
fresh clone needs `-backend-config=backend.hcl` again.

**Explore:**

- See the state from the outside: `aws s3 ls s3://cloudlearn-tf-state --recursive`.
- Plan once more, then list every version of every object:
  `aws s3api list-object-versions --bucket cloudlearn-tf-state --prefix bootstrap/ --output table`.
  Next to the state's versions, look for `terraform.tfstate.tflock`. That is the lock file:
  Terraform created it while it worked and deleted it afterwards, and versioning kept the trace.
- Click **Destroy**. Which line in `main.tf` stops it, and why do you want that here?
- **Tear it down (optional):** delete `backend.tf` and run `terraform init -migrate-state`
  (answer `yes`) to bring the state home. Then replace the `lifecycle` block with
  `force_destroy = true`, apply, and destroy.
