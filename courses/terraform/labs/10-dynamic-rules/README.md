# Challenge: rules from data, prod from dev

The same code serves dev and prod. Only `terraform.tfvars` differs, and the code works out the
rest. There is no starter code this time, only these requirements.

**Variables** (values are in `terraform.tfvars`):

- `environment`: a string, either `dev` or `prod`. Reject anything else.
- `ingress_rules`: a map of objects with `port` (number) and `cidr_blocks` (list of strings).

**Resources:**

- A security group named `dynamic-web-<environment>` with one inbound TCP rule per entry of
  `ingress_rules`: from and to the entry's `port`, open to its `cidr_blocks`, with the map key
  as the rule's description. Generate the rules from the variable; don't write them out.
- SSH is for dev only. When the environment is `prod`, the entry named `ssh` produces no rule.
- In `prod` only, a CloudWatch log group `/dynamic-web/<environment>/audit` that keeps logs for
  365 days. In `dev`, create no log group at all.

**Outputs:**

- `rule_ports`: a list of the ports the security group opens.
- `audit_log_group`: the log group's name, or `null` when there is none.

Apply with the dev values, then **Run checks**. The checks also plan with other values, such as
`environment=prod` and a different `ingress_rules` map, so make sure the code follows the data.

**Explore:**

- `terraform plan -var environment=prod` shows what prod would get without applying it. Why
  does the plan replace the security group instead of updating it?
- `terraform plan -var environment=test`: where does it fail, and how early?
- `terraform console`: `[for name, rule in var.ingress_rules : "${name}:${rule.port}"]`.
