# Make a PostgreSQL database highly available

The order service's database was set up in a hurry for launch day, and it shows. An audit found:

- It is **publicly accessible** and its security group accepts PostgreSQL from **anywhere**.
- The master password is **hard-coded** in a Terraform variable — and therefore in the state.
- It runs in **one AZ**: an AZ outage takes the order service down.
- Storage is **not encrypted**, automated backups are **off**, and the 20 GiB disk will fill up.
- The reporting team runs heavy queries against it during business hours.

```mermaid
flowchart LR
  app[App servers<br/>saa-orders-app] -- "TCP 5432" --> primary
  subgraph data[Data subnets]
    primary[(saa-orders-db<br/>primary, AZ 1)] -- synchronous --> standby[(standby, AZ 2)]
    primary -- asynchronous --> replica[(saa-orders-replica<br/>read replica)]
  end
  reports[Reporting] --> replica
```

`network.tf` already has the VPC, the subnets, the application servers' security group and a
DB subnet group with the two **data** subnets. Your work is in `database.tf`.

1. **Close the network.** In `aws_vpc_security_group_ingress_rule.db_postgres`, replace
   `cidr_ipv4 = "0.0.0.0/0"` with `referenced_security_group_id = aws_security_group.app.id`,
   and set `publicly_accessible = false` on the database.
2. **Stop managing the password.** Delete the `db_password` variable and the `password`
   argument, and add `manage_master_user_password = true`. RDS generates the password, stores it
   in AWS Secrets Manager and rotates it; the application reads it from there.
3. **Add a standby.** Set `multi_az = true`. RDS keeps a synchronous standby in another AZ and
   fails over to it automatically, behind the same endpoint.
4. **Encrypt.** Set `storage_encrypted = true`. Encryption can only be chosen when a database is
   created, so the plan shows the instance being **replaced** — fine here, because it holds no data.
5. **Back up and grow.** Set `backup_retention_period = 7` (point-in-time recovery for a week),
   pick a quiet `backup_window` such as `"03:00-03:30"`, and add `max_allocated_storage = 100`
   so storage grows automatically before it fills.
6. **Offload reporting.** Add a read replica:

   ```hcl
   resource "aws_db_instance" "replica" {
     identifier          = "saa-orders-replica"
     replicate_source_db = aws_db_instance.orders.identifier
     instance_class      = "db.t4g.micro"

     # Inherited from the source; stated here so that Terraform's plan matches it.
     storage_encrypted = true

     vpc_security_group_ids = [aws_security_group.db.id]
     publicly_accessible    = false

     apply_immediately   = true
     skip_final_snapshot = true
   }
   ```

   The replica inherits the engine, storage, encryption and credentials from its source.
7. **Apply**, then **Run checks**. Add a `replica_endpoint` output if you like.

:::note About the emulator
The emulator records the database settings, but it does not run a standby or replicate data,
so it cannot demonstrate a failover. **Apply** and **Destroy** each take two or three minutes
while Terraform waits for the instances; on AWS, creating a Multi-AZ instance and a replica
takes 15 to 30 minutes. On a real account, remember **Destroy**: Multi-AZ doubles the instance
cost.
:::

**Explore:**

- Run `aws rds describe-db-instances --db-instance-identifier saa-orders-db --query 'DBInstances[0].MasterUserSecret'`,
  then `aws secretsmanager get-secret-value --secret-id <SecretArn>`. Who can read this secret,
  and how would an application on EC2 get permission?
- On AWS, `aws rds reboot-db-instance --db-instance-identifier saa-orders-db --force-failover`
  tests a failover. Which endpoint would the application use before and after, and why does that
  matter for DNS caching?
- Set `deletion_protection = true`, **Apply**, and try **Destroy**. What happens? Set it back to
  `false` and **Apply** before you destroy the lab.
