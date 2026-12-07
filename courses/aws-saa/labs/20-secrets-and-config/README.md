# Move secrets out of plain text

The order service reads its configuration from Parameter Store. Every value is a plain
`String` parameter — including the database password, which is also written in `secrets.tf`, so it
lives in Git history and in the Terraform state. The service's role can read every parameter and
secret in the account and decrypt with any KMS key. Disaster recovery runs in **us-west-2**, which
can't read any of it if us-east-1 is down.

| # | Requirement |
|---|---|
| 1 | The service has its own **customer managed KMS key**, `alias/saa-orders`, with automatic rotation. It is a **multi-Region key** with a replica in us-west-2. |
| 2 | The database credentials live in **Secrets Manager** as `saa-orders/db`, encrypted with the key, with a **new generated password**, and replicated to us-west-2 with the replica key |
| 3 | No secret value is stored in the **Terraform state** |
| 4 | The session key is a **SecureString** parameter encrypted with the key; settings that aren't secret stay `String` parameters; the old password parameter is gone |
| 5 | The role `saa-orders-app` can read only `saa-orders/db` and the parameters under `/saa/orders`, and can decrypt with the key only **through Secrets Manager and Parameter Store** |

```mermaid
flowchart LR
  app[ECS task<br/>role saa-orders-app] -->|GetSecretValue| sm[(Secrets Manager<br/>saa-orders/db)]
  app -->|GetParametersByPath| ps[(Parameter Store<br/>/saa/orders/*)]
  sm & ps -->|kms:Decrypt via the service| key{{KMS key<br/>alias/saa-orders}}
  sm -. replica .-> smdr[(saa-orders/db<br/>us-west-2)]
  key -. replica key .-> keydr{{Replica key<br/>us-west-2}}
```

## Steps

**1. Create the key.** In `secrets.tf`, add a multi-Region key with rotation, its alias, and a
replica in us-west-2. The key policy gives the account full control; that statement is what lets
IAM policies, such as the app role's, grant access to the key.

```hcl
resource "aws_kms_key" "orders" {
  description             = "Order service secrets and configuration"
  multi_region            = true
  enable_key_rotation     = true
  deletion_window_in_days = 7 # Lab only: the minimum. Production keys keep the default 30 days.

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AccountAdministersKey"
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::${local.account_id}:root" }
      Action    = "kms:*"
      Resource  = "*"
    }]
  })
}

resource "aws_kms_alias" "orders" {
  name          = "alias/saa-orders"
  target_key_id = aws_kms_key.orders.key_id
}

resource "aws_kms_replica_key" "orders_dr" {
  provider                = aws.dr
  description             = "Order service secrets (DR replica)"
  primary_key_arn         = aws_kms_key.orders.arn
  deletion_window_in_days = 7
}
```

**2. Move the password to Secrets Manager.** Delete the `db_password` parameter and add a secret
that is replicated to us-west-2. Secrets Manager generates the new password with an **ephemeral**
resource, whose value exists only while Terraform runs, and the secret version receives it through
the **write-only** argument `secret_string_wo`, which Terraform never saves.

```hcl
resource "aws_secretsmanager_secret" "db" {
  name                    = "saa-orders/db"
  description             = "Order database credentials"
  kms_key_id              = aws_kms_key.orders.arn
  recovery_window_in_days = 0 # Lab only: delete at once on Destroy. Keep the 7-30 day window in production.

  replica {
    region     = "us-west-2"
    kms_key_id = aws_kms_replica_key.orders_dr.arn
  }
}

ephemeral "aws_secretsmanager_random_password" "db" {
  password_length     = 32
  exclude_punctuation = true
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id = aws_secretsmanager_secret.db.id
  secret_string_wo = jsonencode({
    username = "orders_app"
    password = ephemeral.aws_secretsmanager_random_password.db.random_password
  })
  secret_string_wo_version = 1 # Increase to write a new password.
}
```

**3. Protect the session key.** Generate a new session key the same way and store it as a
`SecureString` encrypted with your key:

```hcl
ephemeral "aws_secretsmanager_random_password" "session" {
  password_length     = 48
  exclude_punctuation = true
}

resource "aws_ssm_parameter" "session_key" {
  name             = "/saa/orders/session-key"
  type             = "SecureString"
  key_id           = aws_kms_key.orders.arn
  value_wo         = ephemeral.aws_secretsmanager_random_password.session.random_password
  value_wo_version = 1
}
```

**4. Narrow the role.** In `app.tf`, replace the policy's single statement with three:

```hcl
Statement = [
  {
    Sid      = "ReadDatabaseSecret"
    Effect   = "Allow"
    Action   = "secretsmanager:GetSecretValue"
    Resource = aws_secretsmanager_secret.db.arn
  },
  {
    Sid    = "ReadConfiguration"
    Effect = "Allow"
    Action = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    Resource = [
      "arn:aws:ssm:us-east-1:${local.account_id}:parameter/saa/orders",
      "arn:aws:ssm:us-east-1:${local.account_id}:parameter/saa/orders/*",
    ]
  },
  {
    Sid      = "DecryptThroughSecretsManagerAndParameterStore"
    Effect   = "Allow"
    Action   = "kms:Decrypt"
    Resource = aws_kms_key.orders.arn
    Condition = {
      StringEquals = {
        "kms:ViaService" = ["secretsmanager.us-east-1.amazonaws.com", "ssm.us-east-1.amazonaws.com"]
      }
    }
  },
]
```

The `kms:ViaService` condition means the role can decrypt only when Secrets Manager or Parameter
Store calls KMS for it: stolen credentials can't call `kms:Decrypt` on other data encrypted with
the key.

**5.** Click **Apply**, then **Run checks**. In the terminal, compare what the state holds with what
Secrets Manager returns:

```bash
terraform state show aws_secretsmanager_secret_version.db
aws secretsmanager get-secret-value --secret-id saa-orders/db --query SecretString --output text
```

:::note About the emulator
The emulator stores the keys, secrets, replicas and parameters, but it doesn't evaluate IAM or key
policies, so the checks read the policies instead of trying calls with the role. On AWS, each
customer managed key costs $1 a month (the replica too), each secret $0.40 a month, and standard
parameters are free. Lab settings delete the secret at once and the keys after 7 days on
**Destroy**; in production, keep recovery windows so that a mistaken delete can be undone.
:::

**Explore:**

- The database password should change every 30 days without downtime. What does Secrets Manager
  need for that, and why would you use the alternating-users strategy for a busy database?
- An auditor asks who decrypted the session key last week. Where would you look, and which
  details does each entry show?
- Why didn't you replicate the parameters to us-west-2, and how would the recovery Region get its
  configuration?
