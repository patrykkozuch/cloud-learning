# The order API's servers run with this role.
resource "aws_iam_role" "app" {
  name = "saa-orders-app"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_instance_profile" "app" {
  name = "saa-orders-app"
  role = aws_iam_role.app.name
}

# "Temporary, until we know what the API needs."
resource "aws_iam_role_policy" "app" {
  name = "order-api"
  role = aws_iam_role.app.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "*"
      Resource = "*"
    }]
  })
}
