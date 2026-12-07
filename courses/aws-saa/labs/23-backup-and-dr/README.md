# Back up the order service and survive a Regional outage

The order service keeps its data in the DynamoDB table `saa-orders`. Someone started on backups:
there is a vault, a plan and a selection, but the plan runs once a week, keeps backups for 7
days, backs up the wrong table, and stores everything in us-east-1 with an AWS managed key.
Anyone allowed to delete recovery points could wipe them all.

The business asks for:

| # | Requirement |
|---|---|
| 1 | Backups are encrypted with a **customer managed KMS key** in the `saa-orders-vault` vault |
| 2 | A recovery vault `saa-orders-dr` in **us-west-2**, encrypted with its own key in that Region |
| 3 | A backup **every day at 05:00 UTC**, kept for **35 days**, and **copied to the recovery vault**, where copies are also kept 35 days |
| 4 | Everything tagged **`backup = daily`** is backed up, so new resources only need the tag |
| 5 | `saa-orders` can be restored **to any second** of the last 35 days and carries the tag; `saa-sessions` holds data that expires within an hour and is not backed up |
| 6 | Nobody can delete a recovery point before it is **7 days** old, and no retention can exceed **365 days** |

```mermaid
flowchart LR
  subgraph east[us-east-1]
    t[(saa-orders<br/>tag backup=daily<br/>+ point-in-time recovery)]
    plan[Backup plan<br/>daily 05:00 UTC, 35 days] --> sel[Selection:<br/>tag backup=daily]
    sel -.-> t
    plan --> v[(saa-orders-vault<br/>customer managed key<br/>vault lock 7-365 days)]
  end
  subgraph west[us-west-2]
    dr[(saa-orders-dr<br/>its own key)]
  end
  v -->|copy action| dr
```

Complete the **TODOs** in `backup.tf` and `tables.tf`, then **Init**, **Apply** and
**Run checks**:

1. Add an `aws_kms_key` (with `enable_key_rotation = true`) and set the vault's `kms_key_arn`.
2. Add a second key and an `aws_backup_vault` named `saa-orders-dr`, both with
   `provider = aws.dr`.
3. In the plan's rule, set the schedule to `cron(0 5 * * ? *)` and `delete_after = 35`, and add:

   ```hcl
   copy_action {
     destination_vault_arn = aws_backup_vault.orders_dr.arn

     lifecycle {
       delete_after = 35
     }
   }
   ```

4. Replace the selection's `resources` list with a `selection_tag` block for `backup = daily`.
5. In `tables.tf`, add a `point_in_time_recovery` block with `enabled = true` and the tag
   `backup = "daily"` to the orders table.
6. Add an `aws_backup_vault_lock_configuration` for the vault with `min_retention_days = 7` and
   `max_retention_days = 365`.

:::note About the emulator
The emulator runs on-demand backup jobs and enforces the vault lock, so the last check backs up
the orders table and then tries to delete the new recovery point. It doesn't run scheduled jobs or
copy jobs, so the copy to us-west-2 is checked in the plan. The lock here is in **governance
mode**, which privileged users can still remove; adding `changeable_for_days` makes it a
**compliance-mode** lock that nobody can remove after the cooling-off period — test with
governance mode first. On AWS, copying DynamoDB backups across Regions needs AWS Backup's advanced
DynamoDB features, which are on by default unless the account used AWS Backup before November
2021. Backups cost per GB-month, plus per GB copied between Regions.
:::

**Explore:**

- List the recovery points, then try to delete one yourself:

  ```bash
  aws backup list-recovery-points-by-backup-vault --backup-vault-name saa-orders-vault \
    --query "RecoveryPoints[].[RecoveryPointArn, Status]" --output table
  ```

- A developer runs a script that deletes half the orders at 14:32. Which do you restore from —
  the 05:00 backup or point-in-time recovery — and to what time? Both restore into a **new**
  table: how does the application switch to it?
- The plan gives an RPO of up to 24 hours for anything restored from the daily backups. What
  would you change for an RPO of one hour — and which resources would need continuous backups?
- Ransomware with stolen administrator credentials could also delete the vault's key. How would a
  backup copy in a separate **recovery account** (or a **logically air-gapped vault**) protect
  against that?
