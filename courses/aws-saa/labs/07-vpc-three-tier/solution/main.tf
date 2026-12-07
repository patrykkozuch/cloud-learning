# Address plan: one /24 per tier per Availability Zone, keyed by the AZ's letter.
locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  public_cidrs = { a = "10.20.0.0/24", b = "10.20.1.0/24" }
  app_cidrs    = { a = "10.20.10.0/24", b = "10.20.11.0/24" }
  data_cidrs   = { a = "10.20.20.0/24", b = "10.20.21.0/24" }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-three-tier"
  }
}

# ---------------------------------------------------------------- public tier

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "saa-three-tier"
  }
}

# One public subnet per AZ: for_each creates aws_subnet.public["a"] and aws_subnet.public["b"].
resource "aws_subnet" "public" {
  for_each = local.azs

  vpc_id                  = aws_vpc.main.id
  availability_zone       = each.value
  cidr_block              = local.public_cidrs[each.key]
  map_public_ip_on_launch = true

  tags = {
    Name = "saa-public-${each.key}"
    Tier = "public"
  }
}

# What makes these subnets public: a default route to the internet gateway.
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name = "saa-public"
  }
}

resource "aws_route_table_association" "public" {
  for_each = aws_subnet.public

  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

# ---------------------------------------------------------------- application tier

resource "aws_subnet" "app" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.app_cidrs[each.key]

  tags = {
    Name = "saa-app-${each.key}"
    Tier = "app"
  }
}

# A zonal NAT gateway is redundant only inside its AZ, so each AZ gets its own.
resource "aws_eip" "nat" {
  for_each = local.azs

  domain = "vpc"

  tags = {
    Name = "saa-nat-${each.key}"
  }
}

resource "aws_nat_gateway" "main" {
  for_each = local.azs

  allocation_id = aws_eip.nat[each.key].id
  subnet_id     = aws_subnet.public[each.key].id

  tags = {
    Name = "saa-nat-${each.key}"
  }

  # The NAT gateway needs the internet gateway to reach the internet.
  depends_on = [aws_internet_gateway.main]
}

# Each AZ's app subnet uses the NAT gateway in the same AZ: no cross-AZ dependency.
resource "aws_route_table" "app" {
  for_each = local.azs

  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main[each.key].id
  }

  tags = {
    Name = "saa-app-${each.key}"
  }
}

resource "aws_route_table_association" "app" {
  for_each = local.azs

  subnet_id      = aws_subnet.app[each.key].id
  route_table_id = aws_route_table.app[each.key].id
}

# ---------------------------------------------------------------- data tier

resource "aws_subnet" "data" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.data_cidrs[each.key]

  tags = {
    Name = "saa-data-${each.key}"
    Tier = "data"
  }
}

# Only the implicit local route: the databases cannot reach the internet, nor be reached from it.
resource "aws_route_table" "data" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "saa-data"
  }
}

resource "aws_route_table_association" "data" {
  for_each = aws_subnet.data

  subnet_id      = each.value.id
  route_table_id = aws_route_table.data.id
}
