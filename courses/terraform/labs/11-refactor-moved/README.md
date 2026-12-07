# Refactor without replacing anything

`main.tf` is version 1 of the shop's messaging. It works, but the names are poor (`q1`, `q2`),
the parameters use `count`, and the legacy bucket now belongs to the reporting team. You'll
rewrite it as version 2 without destroying or recreating a single object.

## Step 1: deploy version 1

1. **Init** and **Apply** `main.tf` unchanged. Run `terraform state list` and note the
   addresses.

## Step 2: switch to version 2

2. Replace the whole content of `main.tf` with version 2:

   ```hcl
   # Records when version 1 was deployed. The checks use it as evidence: leave it alone.
   resource "time_static" "deployed" {}

   locals {
     services = toset(["orders", "payments"])
   }

   module "queue" {
     source   = "./modules/queue"
     for_each = local.services

     name = "refactor-${each.key}"
   }

   # Publishes each queue's URL for the services that use it.
   resource "aws_ssm_parameter" "url" {
     for_each = local.services

     name  = "/refactor/${each.key}/queue-url"
     type  = "String"
     value = module.queue[each.key].url
   }
   ```

3. Click **Init** (the module must be installed), then **Plan**. **Don't apply.** Count the
   resources the plan would destroy and create. Each one is an object that already exists
   under another address.

## Step 3: tell Terraform what moved

4. Create `refactor.tf`. Add a `moved` block for every address that changed: two queues into
   module instances, two parameters from `[0]` and `[1]` to keys. Add a `removed` block that
   lets go of the bucket without destroying it.
5. Plan after each block. When the plan shows only moves (`has moved to`) and the bucket
   being removed from the state, with 0 to add, change or destroy, click **Apply**.
6. **Run checks**. One check compares creation times with `time_static.deployed`, so a
   queue that was destroyed and recreated is caught even though its name and URL are unchanged.

**Explore:**

- After the apply, delete the `moved` blocks and plan. Nothing changes. So why keep them in
  the code? Think of the production copy of this configuration, or a teammate's branch. Put
  them back.
- `terraform state list` again. Compare the addresses with step 1.
- `aws s3 ls` shows the legacy bucket still exists. `terraform state list` doesn't list it.
