# ---------------------------------------------------------------- the hub

# No default route table: every attachment is placed explicitly, so nothing is connected by accident.
resource "aws_ec2_transit_gateway" "hub" {
  description                     = "Hub for prod, dev and shared services"
  default_route_table_association = "disable"
  default_route_table_propagation = "disable"

  tags = {
    Name = "saa-hub"
  }
}

resource "aws_ec2_transit_gateway_vpc_attachment" "this" {
  for_each = local.vpcs

  transit_gateway_id = aws_ec2_transit_gateway.hub.id
  vpc_id             = aws_vpc.this[each.key].id
  subnet_ids         = [aws_subnet.this["${each.key}-a"].id, aws_subnet.this["${each.key}-b"].id]

  transit_gateway_default_route_table_association = false
  transit_gateway_default_route_table_propagation = false

  tags = {
    Name = "saa-${each.key}"
  }
}

# ---------------------------------------------------------------- 1. two routing domains

# Spokes (prod, dev) learn only the shared services VPC; shared services learns both spokes.
resource "aws_ec2_transit_gateway_route_table" "spokes" {
  transit_gateway_id = aws_ec2_transit_gateway.hub.id

  tags = {
    Name = "saa-spokes"
  }
}

resource "aws_ec2_transit_gateway_route_table" "shared" {
  transit_gateway_id = aws_ec2_transit_gateway.hub.id

  tags = {
    Name = "saa-shared"
  }
}

# ---------------------------------------------------------------- 2. associations: which table an attachment uses

resource "aws_ec2_transit_gateway_route_table_association" "spokes" {
  for_each = toset(["prod", "dev"])

  transit_gateway_attachment_id  = aws_ec2_transit_gateway_vpc_attachment.this[each.key].id
  transit_gateway_route_table_id = aws_ec2_transit_gateway_route_table.spokes.id
}

resource "aws_ec2_transit_gateway_route_table_association" "shared" {
  transit_gateway_attachment_id  = aws_ec2_transit_gateway_vpc_attachment.this["shared"].id
  transit_gateway_route_table_id = aws_ec2_transit_gateway_route_table.shared.id
}

# ---------------------------------------------------------------- 3. propagations: which CIDRs a table learns

resource "aws_ec2_transit_gateway_route_table_propagation" "shared_into_spokes" {
  transit_gateway_attachment_id  = aws_ec2_transit_gateway_vpc_attachment.this["shared"].id
  transit_gateway_route_table_id = aws_ec2_transit_gateway_route_table.spokes.id
}

resource "aws_ec2_transit_gateway_route_table_propagation" "spokes_into_shared" {
  for_each = toset(["prod", "dev"])

  transit_gateway_attachment_id  = aws_ec2_transit_gateway_vpc_attachment.this[each.key].id
  transit_gateway_route_table_id = aws_ec2_transit_gateway_route_table.shared.id
}

# ---------------------------------------------------------------- 4. VPC routes towards the hub

locals {
  # Which destination VPCs each VPC sends to the transit gateway.
  vpc_routes = {
    "prod-to-shared" = { from = "prod", to = "shared" }
    "dev-to-shared"  = { from = "dev", to = "shared" }
    "shared-to-prod" = { from = "shared", to = "prod" }
    "shared-to-dev"  = { from = "shared", to = "dev" }
  }
}

resource "aws_route" "to_hub" {
  for_each = local.vpc_routes

  route_table_id         = aws_route_table.this[each.value.from].id
  destination_cidr_block = local.vpcs[each.value.to]
  transit_gateway_id     = aws_ec2_transit_gateway.hub.id

  # The attachment must exist before a VPC route can point at the transit gateway.
  depends_on = [aws_ec2_transit_gateway_vpc_attachment.this]
}
