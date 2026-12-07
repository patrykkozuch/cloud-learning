# Organization guardrails with SCPs

Your company is moving to a multi-account setup. The security team wrote down four rules that
must hold in **every member account, for every user, administrators included**:

1. No account may leave the organization.
2. Nobody may switch off CloudTrail, GuardDuty or AWS Config.
3. Production and non-production workloads run only in **eu-central-1** and **eu-west-1**.
4. Sandbox accounts may only launch small, burstable instances (`t3.*` and `t4g.*`).

```mermaid
flowchart TB
  root["Root<br/>rules 1 and 2"] --> sec[Security]
  root --> wl["Workloads<br/>rule 3"]
  root --> sb["Sandbox<br/>rule 4"]
  wl --> prod[Prod]
  wl --> np[NonProd]
```

`organization.tf` creates the organization and part of the OU tree. `guardrails.tf` has rule 1
as a worked example. Your job:

1. Finish the OU tree in `organization.tf`: Workloads needs two child OUs, **Prod** and **NonProd**.
2. In `guardrails.tf`, write rules 2, 3 and 4 as service control policies and attach each one at
   the right level of the tree.
3. **Init**, **Apply**, **Run checks**.

:::tip Where to attach
An SCP applies to every account below the node it is attached to. Attach a rule as high as it is
true, and no higher: rule 3 belongs on Workloads, not on the root — the Security OU's accounts may
need other Regions for global logging.
:::

:::note About the emulator
The emulator stores your organization and policies but does not enforce SCPs. The checks read
the policies back and evaluate them the way AWS would. On AWS, Organizations is free; a real
organization needs a management account, which you would never use for workloads.
:::

**Explore:**

- Run `aws organizations list-policies-for-target --target-id <Prod OU id> --filter SERVICE_CONTROL_POLICY`.
  Rule 3 is not listed. Why does it still apply to accounts in Prod?
- Which accounts would rule 2 *not* protect? (Hint: one account is never affected by SCPs.)
- Change rule 4 to an allow-list instead: what else would you have to remove from the Sandbox OU?
