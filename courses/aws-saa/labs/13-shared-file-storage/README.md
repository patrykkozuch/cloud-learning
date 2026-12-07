# Share files between web servers with Amazon EFS

The shop's web servers run in two AZs. Customers upload product photos, and every server must
see every upload immediately — local disks or EBS volumes cannot do that, because an EBS volume
belongs to one AZ and normally one instance. **Amazon EFS** is a regional NFS file system that
many instances in many AZs mount at once.

| # | Requirement |
|---|---|
| 1 | Uploads are encrypted at rest |
| 2 | Servers in **both** AZs mount the file system locally, and keep working if the other AZ fails |
| 3 | Only the app servers' security group can reach NFS (TCP 2049) |
| 4 | Photos nobody opened for 30 days move to **Infrequent Access**, after 90 days to **Archive**, and back to Standard when someone opens them |
| 5 | Upload bursts are served without provisioning throughput in advance |
| 6 | The application always works in `/uploads` as user and group `1001`, whatever its local user is |
| 7 | NFS connections without TLS are refused, and clients mount and write only through the application's access point, without root access |

`network.tf` has the VPC, the app subnets and the app servers' security group. Complete the
**TODOs** in `storage.tf`, then **Init**, **Apply** and **Run checks**.

```mermaid
flowchart LR
  subgraph a[AZ a]
    web1[Web server] --> mta[Mount target]
  end
  subgraph b[AZ b]
    web2[Web server] --> mtb[Mount target]
  end
  mta & mtb --> efs[(EFS saa-uploads<br/>Standard → IA → Archive)]
  ap[Access point /uploads<br/>uid/gid 1001] -.-> efs
```

:::note About the emulator
The emulator stores the file system, mount targets, access point and policies, but nothing can
mount it here. On an instance you would mount with the EFS mount helper:
`sudo mount -t efs -o tls,accesspoint=<access point ID> <file system ID>:/ /mnt/uploads`.
:::

**Explore:**

- `aws efs describe-lifecycle-configuration --file-system-id <id>` shows the tiering rules. Why
  is reading a file from IA or Archive cheaper to store but more expensive per access?
- Which storage would you pick instead if the servers ran Windows and needed SMB? And for a
  shared scratch space for an HPC cluster reading training data from S3?
- `encrypted = true` uses the AWS managed key `aws/elasticfilesystem`. What would change with a
  customer managed key (`kms_key_id`)?
