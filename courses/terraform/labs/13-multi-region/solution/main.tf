# One configuration, three regions.

data "aws_region" "current" {}

resource "aws_ssm_parameter" "home" {
  name  = "/multiregion/home"
  type  = "String"
  value = "served from ${data.aws_region.current.region}"
}

data "aws_region" "eu" {
  provider = aws.eu
}

resource "aws_ssm_parameter" "eu" {
  provider = aws.eu

  name  = "/multiregion/eu-only"
  type  = "String"
  value = "customer data stays in the EU"
}

module "greeting" {
  source = "./modules/replicated-param"

  providers = {
    aws.primary = aws
    aws.replica = aws.eu
  }

  name  = "/multiregion/greeting"
  value = "hello"
}

# AWS provider v6: a region per resource, no alias needed (same account, same settings).
resource "aws_ssm_parameter" "sydney" {
  region = "ap-southeast-2"

  name  = "/multiregion/sydney"
  type  = "String"
  value = "g'day"
}
