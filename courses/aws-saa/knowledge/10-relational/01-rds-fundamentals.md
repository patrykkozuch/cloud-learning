---
title: Amazon RDS fundamentals
minutes: 25
objectives:
  - Explain what Amazon RDS manages for you and when RDS Custom or self-managed EC2 fits better
  - Place a DB instance in private subnets and control access with security groups, IAM and managed credentials
  - Encrypt databases at rest and in transit, including an existing unencrypted database
  - Recover data with automated backups, point-in-time recovery and manual snapshots
key_points:
  - RDS runs MySQL, PostgreSQL, MariaDB, Oracle, SQL Server and Db2 — AWS patches, backs up and fails over; you design schema, queries and access
  - A DB subnet group lists private subnets in at least two AZs; security groups should reference the app tier's security group
  - Let RDS manage the master password in Secrets Manager; use IAM database authentication for short-lived tokens
  - Encryption at rest is chosen at creation; encrypt an existing database by restoring an encrypted snapshot copy
  - Automated backups (up to 35 days) give point-in-time recovery to a new instance; manual snapshots are kept until you delete them
pretest: [rds-pitr, rds-iam-auth]
labs: [rds-ha]
---

**Amazon RDS** runs relational database engines for you: **MySQL, PostgreSQL, MariaDB, Oracle,
SQL Server and Db2** (Aurora, covered later, is AWS's own MySQL- and PostgreSQL-compatible
engine). AWS provisions the hardware, installs and patches the engine and operating system,
takes backups, replaces failed hosts and runs failovers. You choose the instance class and
storage, design the schema, tune queries and control access. You do **not** get operating
system access.

| Option | You manage | Choose it when |
|---|---|---|
| **Amazon RDS** | Schema, queries, users, settings through parameter groups | Almost always — the least operational effort |
| **RDS Custom** (Oracle, SQL Server) | Also the OS and engine customizations | A legacy application needs OS access or custom agents, but you still want automated backups |
| **Database on EC2** | Everything | An engine or version RDS does not offer, or full control is required |

```question
id: rds-managed-vs-ec2
domain: performant
prompt: >-
  A company runs PostgreSQL on EC2 instances it patches and backs up by hand. It wants to reduce
  operational effort while keeping PostgreSQL compatibility, and needs no access to the operating
  system. What should a solutions architect recommend?
choices:
  - text: Migrate to Amazon RDS for PostgreSQL
    correct: true
  - text: Migrate to RDS Custom
    why: RDS Custom is for Oracle and SQL Server workloads that need OS access.
  - text: Keep EC2 and add a cron job for backups
    why: Still leaves patching, failover and monitoring to the company.
  - text: Migrate to Amazon DynamoDB
    why: A different data model; the application would need rewriting.
explanation: RDS automates patching, backups and failover for standard engines without OS access.
```

## Network and access

- A **DB subnet group** lists the subnets RDS may use — private subnets in **at least two AZs**,
  so a Multi-AZ standby or a replacement can be placed in another AZ.
- Set **publicly accessible** to **No**. A **security group** on the instance should allow the
  database port only from the **application tier's security group**, not from CIDR ranges.
- **Credentials.** Let RDS **manage the master password in AWS Secrets Manager**: it generates
  the password, stores it encrypted with KMS and rotates it. Applications read the secret through
  their IAM role. For application users, Secrets Manager can rotate other database credentials
  with a rotation function.
- **IAM database authentication** (MySQL, MariaDB, PostgreSQL) replaces passwords with
  authentication tokens that are valid for 15 minutes, generated with the caller's IAM
  credentials — no secret to store at all.

```question
id: rds-secrets-rotation
domain: secure
prompt: >-
  Developers keep an RDS for MySQL password in an application configuration file. Security wants
  the password removed from code, encrypted, and rotated automatically, with the LEAST effort.
  What should be used?
choices:
  - text: Let RDS manage the master user password in AWS Secrets Manager, and have the application read the secret through its IAM role
    correct: true
  - text: Store the password in an encrypted S3 object
    why: S3 provides no rotation, and the application must still handle the secret.
  - text: Store the password in an SSM Parameter Store String parameter
    why: A plain String parameter is not encrypted, and Parameter Store does not rotate passwords.
  - text: Put the password in an environment variable of the EC2 instances
    why: Still a static secret, visible to anyone who can see the instance configuration.
explanation: Secrets Manager stores credentials encrypted with KMS and rotates them; RDS can manage the master password there for you.
```

## Encryption

- **At rest**: turn on **storage encryption** (AWS KMS) when you create the instance. It covers
  the storage, automated backups, snapshots and read replicas. It cannot be turned on later or
  turned off.
- To encrypt an **existing** database: take a **snapshot → copy it with encryption → restore** a
  new instance from the copy, then switch the application to it.
- **In transit**: connect with TLS. To require it, set `rds.force_ssl = 1` (PostgreSQL — the
  default from version 15) or `require_secure_transport = ON` (MySQL, MariaDB) in a custom
  **parameter group**. Parameter groups hold engine settings; **option groups** add engine
  features such as Oracle TDE or SQL Server native backups.

## Backups and recovery

- **Automated backups**: a daily snapshot in the backup window plus transaction logs, kept for
  **1 to 35 days** (0 turns them off). They allow **point-in-time recovery** to any second in the
  retention period, typically up to the last five minutes.
- **Restoring always creates a new DB instance** with a new endpoint — from a point in time or a
  snapshot. Point the application at the new endpoint.
- **Manual snapshots** are kept until you delete them, survive deletion of the instance, and can be
  copied to other Regions and shared with other accounts. Use them, or **AWS Backup**, for
  retention longer than 35 days.
- **Cross-Region automated backups** replicate snapshots and logs to another Region for
  point-in-time recovery there.
- **Deletion protection** blocks deleting the instance until it is turned off.

:::exam
"Restore the database to the state it was in at 10:41 this morning" → **point-in-time recovery**
(a new instance). "Keep backups for seven years" → **manual snapshots or AWS Backup** (automated
backups stop at 35 days). "Encrypt an existing unencrypted RDS database" → **snapshot, copy
encrypted, restore**.
:::

```card
id: c-rds-backup-vs-snapshot
front: Automated backups or manual snapshots?
back: Automated backups — daily snapshot plus transaction logs, 1 to 35 days, point-in-time recovery, deleted with the instance unless retained. Manual snapshots — kept until you delete them, copyable across Regions and accounts, for long retention.
```

```reflect
prompt: An auditor asks how quickly, and to what point, you could recover if a developer ran DELETE without a WHERE clause on the orders table at 14:05. What would you answer for an RDS instance with seven days of automated backups?
answer: >-
  We can restore to a new instance at 14:04:59 with point-in-time recovery — any second within the
  seven days, up to about five minutes ago. The restore creates a new instance, which takes some
  minutes to an hour depending on size; then we either point the application at it or copy the
  lost rows back into the original database. Testing the procedure regularly tells us the real
  recovery time.
```
