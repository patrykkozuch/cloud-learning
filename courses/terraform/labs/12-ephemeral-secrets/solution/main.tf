# The password is generated, stored and copied without ever being written to the state.

# A new value is generated on every run, but write-only arguments only send it when their
# version changes, so the stored password stays the same until you rotate it.
ephemeral "random_password" "db" {
  length           = 24
  override_special = "!#$%^&*()-_=+"
}

resource "aws_secretsmanager_secret" "db" {
  name                    = "ephemeral-lab/db-password"
  recovery_window_in_days = 0 # delete at once on destroy; fine for a lab, not for production
}

resource "aws_secretsmanager_secret_version" "db" {
  secret_id                = aws_secretsmanager_secret.db.id
  secret_string_wo         = ephemeral.random_password.db.result
  secret_string_wo_version = 2 # bumped from 1 to rotate the password
}

# Read the stored password back, after the version above has been written.
ephemeral "aws_secretsmanager_secret_version" "db" {
  secret_id  = aws_secretsmanager_secret.db.id
  depends_on = [aws_secretsmanager_secret_version.db]
}

# A legacy service reads the same password from Parameter Store.
resource "aws_ssm_parameter" "db" {
  name             = "/ephemeral-lab/db-password"
  type             = "SecureString"
  value_wo         = ephemeral.aws_secretsmanager_secret_version.db.secret_string
  value_wo_version = 2
}
