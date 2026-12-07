# DNS for the shop. Each Region's site sits behind a Network Load Balancer with a static IP:
#   us-east-1 (primary) 192.0.2.10    us-west-2 (standby) 198.51.100.10
# The API's current version (blue) answers on 192.0.2.20; the new version (green) on 192.0.2.30.

locals {
  primary_ip = "192.0.2.10"
  standby_ip = "198.51.100.10"
  blue_ip    = "192.0.2.20"
  green_ip   = "192.0.2.30"
}

resource "aws_route53_zone" "shop" {
  name = "saa-shop.example"
}

# TODO (steps 1-3): health-check the primary site and fail over to the standby site.
resource "aws_route53_record" "www" {
  zone_id = aws_route53_zone.shop.zone_id
  name    = "www.saa-shop.example"
  type    = "A"
  ttl     = 3600
  records = [local.primary_ip]
}

# TODO (step 4): answer for the zone apex (saa-shop.example) with an alias to www.

# TODO (step 5): send 10% of API traffic to the green version.
resource "aws_route53_record" "api" {
  zone_id = aws_route53_zone.shop.zone_id
  name    = "api.saa-shop.example"
  type    = "A"
  ttl     = 60
  records = [local.blue_ip]
}
