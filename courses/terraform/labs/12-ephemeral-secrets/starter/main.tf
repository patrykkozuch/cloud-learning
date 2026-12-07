# The classic way: the password never appears in the code, and plans show it as (sensitive
# value). But it is stored in plain text in the state, three times. Apply this version first,
# find the password in the state, then rewrite it with ephemeral values and write-only arguments.

resource "random_password" "db" {
  length           = 24
  override_special = "!#$%^&*()-_=+"
}

resource "aws_secretsmanager_secret" "db" {
  name                    = "ephemeral-lab/db-password"
  recovery_window_in_days = 0 # delete at once on destroy; fine for a lab, not for production
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id     = aws_secretsmanager_secret.db.id
  secret_string = random_password.db.result
}

# A legacy service reads the same password from Parameter Store.
resource "aws_ssm_parameter" "db" {
  name  = "/ephemeral-lab/db-password"
  type  = "SecureString"
  value = random_password.db.result
}
