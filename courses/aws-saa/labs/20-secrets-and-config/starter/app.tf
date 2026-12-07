# The role that the order service's ECS tasks run with.
resource "aws_iam_role" "app" {
  name = "saa-orders-app"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# TODO (step 4): let the service read only its own secret and parameters, and decrypt them only
# through Secrets Manager and Parameter Store.
resource "aws_iam_role_policy" "app" {
  name = "read-config"
  role = aws_iam_role.app.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "ReadConfiguration"
      Effect   = "Allow"
      Action   = ["ssm:GetParameter*", "secretsmanager:*", "kms:Decrypt"]
      Resource = "*"
    }]
  })
}
