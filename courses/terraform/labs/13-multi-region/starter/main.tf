# One configuration, three regions.

data "aws_region" "current" {}

resource "aws_ssm_parameter" "home" {
  name  = "/multiregion/home"
  type  = "String"
  value = "served from ${data.aws_region.current.region}"
}

# TODO: a data source "aws_region" named "eu" that is read with the eu configuration

# TODO: a parameter "/multiregion/eu-only" in eu-west-1, created through the eu alias,
#       with the value "customer data stays in the EU"

# TODO: a module "greeting" from ./modules/replicated-param that writes "/multiregion/greeting"
#       with the value "hello": primary in the default region, replica in eu-west-1

# TODO: a parameter "/multiregion/sydney" with the value "g'day" in ap-southeast-2. Don't add
#       another alias: AWS provider v6 resources accept their own region argument.
