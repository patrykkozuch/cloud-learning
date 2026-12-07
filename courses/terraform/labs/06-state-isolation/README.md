# Isolate state with folders and workspaces

This workspace has no configuration at the top level. Instead there are two folders, two root
modules with two separate states:

```text
network/   a VPC and two subnets: changes rarely
app/       a security group for the app: changes often
```

A mistake in the app can't touch the network's state, and the two never wait for each other's
lock. But `app/` can't reference `aws_vpc.main` directly, because that resource is in another
configuration. It reads the network's **outputs** from the network's state instead.

The toolbar buttons use `terraform -chdir=FOLDER`, which runs Terraform as if you had changed
into that folder.

## Part 1: two states

1. In `network/main.tf`, add the `vpc_id` and `subnet_ids` outputs, then click **Apply network**.
2. In `app/main.tf`, add the `terraform_remote_state` data source and use its outputs in the
   locals.
3. Click **Plan app**. Which values are already known during plan, and why?
4. Click **Apply app**.

## Part 2: a CLI workspace

5. Create a second workspace for the app, then apply it:

   ```bash
   terraform -chdir=app workspace new test
   terraform -chdir=app workspace list
   ```

   Click **Apply app**. The same code now creates `isolation-app-test`, because the name uses
   `terraform.workspace`.
6. Find the new state: `ls app/terraform.tfstate.d/test/`. Then click **Run checks**.

**Explore:**

- Run `terraform -chdir=app state list` in each workspace (`workspace select default`, then
  `test`). Nothing in the code tells you which workspaces exist. Why is that a risk for
  production?
- Add an output `debug` to the app with the value
  `data.terraform_remote_state.network.outputs`. Which values does it show, and which values
  in the network's state can't you reach this way?
- Clean up in reverse order: destroy the app in both workspaces, then
  `terraform -chdir=app workspace select default` and `workspace delete test`, and finally
  click **Destroy network**.
