# Step 2: backend settings shared by every configuration that keeps its state in the bucket.
# Use them with: terraform init -backend-config=backend.hcl
bucket         = "cloudlearn-tf-state"
region         = "us-east-1"
use_path_style = true # the emulator needs path-style S3 URLs

# TODO: encrypt the state object, and lock the state with a lock file in the bucket
