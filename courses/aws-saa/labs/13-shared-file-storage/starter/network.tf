# A VPC with one app subnet per AZ and the app servers' security group (done for you).
locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  app_cidrs = { a = "10.70.10.0/24", b = "10.70.11.0/24" }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.70.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-shared-files"
  }
}

resource "aws_subnet" "app" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.app_cidrs[each.key]

  tags = {
    Name = "saa-files-app-${each.key}"
  }
}

resource "aws_security_group" "app" {
  name        = "saa-files-app"
  description = "Web servers that share the uploads directory"
  vpc_id      = aws_vpc.main.id
}
