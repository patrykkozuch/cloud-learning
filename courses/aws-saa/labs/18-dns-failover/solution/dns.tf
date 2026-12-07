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

# Route 53 checks the primary site's health endpoint from several locations.
resource "aws_route53_health_check" "primary" {
  ip_address        = local.primary_ip
  fqdn              = "www.saa-shop.example"
  type              = "HTTPS"
  port              = 443
  resource_path     = "/health"
  request_interval  = 30
  failure_threshold = 3

  tags = {
    Name = "saa-primary"
  }
}

# Failover routing: answer with the primary while it is healthy, otherwise with the standby.
resource "aws_route53_record" "www_primary" {
  zone_id         = aws_route53_zone.shop.zone_id
  name            = "www.saa-shop.example"
  type            = "A"
  ttl             = 60
  records         = [local.primary_ip]
  set_identifier  = "primary"
  health_check_id = aws_route53_health_check.primary.id

  failover_routing_policy {
    type = "PRIMARY"
  }
}

resource "aws_route53_record" "www_standby" {
  zone_id        = aws_route53_zone.shop.zone_id
  name           = "www.saa-shop.example"
  type           = "A"
  ttl            = 60
  records        = [local.standby_ip]
  set_identifier = "standby"

  failover_routing_policy {
    type = "SECONDARY"
  }
}

# The zone apex cannot be a CNAME; an alias record answers with www's addresses instead.
resource "aws_route53_record" "apex" {
  zone_id = aws_route53_zone.shop.zone_id
  name    = "saa-shop.example"
  type    = "A"

  alias {
    zone_id                = aws_route53_zone.shop.zone_id
    name                   = "www.saa-shop.example"
    evaluate_target_health = true
  }
}

# Canary release: 90% of DNS answers point to blue, 10% to green.
resource "aws_route53_record" "api" {
  for_each = {
    blue  = { ip = local.blue_ip, weight = 90 }
    green = { ip = local.green_ip, weight = 10 }
  }

  zone_id        = aws_route53_zone.shop.zone_id
  name           = "api.saa-shop.example"
  type           = "A"
  ttl            = 60
  records        = [each.value.ip]
  set_identifier = each.key

  weighted_routing_policy {
    weight = each.value.weight
  }
}
