# Replicate order exports to a second Region

An online shop writes its nightly order exports to `saa-orders-primary` in **us-east-1**. If that
Region becomes unavailable, the finance team must still be able to read recent exports. The
architecture review settled on these requirements:

| # | Requirement | Feature |
|---|---|---|
| 1 | Keep a copy in **us-west-2** | Cross-Region Replication to a second bucket |
| 2 | Both buckets keep every version | Versioning (replication requires it on both sides) |
| 3 | Amazon S3 copies objects on the shop's behalf, with no more access than that | IAM role trusted by `s3.amazonaws.com`, least-privilege policy |
| 4 | Only exports are copied, not the scratch files next to them | Rule filter on the `exports/` prefix |
| 5 | Exports that are deleted for a privacy request disappear from the copy too | Delete marker replication |
| 6 | The copy is rarely read, so it should be cheap to store | Destination storage class Standard-IA |
| 7 | The recovery point objective is 15 minutes, backed by an SLA, and the team gets alerted about late objects | S3 Replication Time Control with metrics |

`providers.tf` has a second provider configuration with the alias `dr` for us-west-2.
`main.tf` has both buckets and the skeleton of everything else. Fill in every **TODO**, then
**Init**, **Apply** and **Run checks**.

```mermaid
flowchart LR
  shop[Export job] --> src[("saa-orders-primary<br/>us-east-1, versioned")]
  src -- "rule exports-to-dr<br/>role saa-orders-replication" --> dst[("saa-orders-dr<br/>us-west-2, versioned<br/>Standard-IA")]
```

:::note About the emulator
The emulator stores the replication configuration but does not copy objects, and it does not
enforce IAM. The checks read the configuration back and evaluate the role's policies the way AWS
would.
:::

**Explore:**

- Read the rule back with `aws s3api get-bucket-replication --bucket saa-orders-primary`.
- On AWS, `aws s3api head-object` on a new export shows `"ReplicationStatus": "PENDING"`, then
  `"COMPLETED"`; the replica shows `"REPLICA"`. What happens to exports that were in the bucket
  before you created the rule?
- If someone permanently deletes a specific version in the primary bucket, what happens to the
  copy? Why is that useful against ransomware?
- The finance team now wants to read the copy in us-west-2 through the same name as the primary.
  Which S3 feature gives one global endpoint for both buckets?
