# The order database as it was first deployed: one instance in one AZ, reachable from
# anywhere, with a password in the code and no backups. Make it production ready.

variable "db_password" {
  description = "Master password for the order database"
  type        = string
  default     = "Orders-2019-Launch!"
  sensitive   = true
}

resource "aws_security_group" "db" {
  name        = "saa-orders-db"
  description = "Order database"
  vpc_id      = aws_vpc.orders.id
}

# TODO (step 1): allow PostgreSQL only from the saa-orders-app security group.
resource "aws_vpc_security_group_ingress_rule" "db_postgres" {
  security_group_id = aws_security_group.db.id
  description       = "PostgreSQL"
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_db_instance" "orders" {
  identifier     = "saa-orders-db"
  engine         = "postgres"
  engine_version = "16"
  instance_class = "db.t4g.micro"

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = false # TODO (step 4)

  db_name  = "orders"
  username = "orders_admin"
  password = var.db_password # TODO (step 2)

  db_subnet_group_name   = aws_db_subnet_group.orders.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = true # TODO (step 1)

  multi_az                = false # TODO (step 3)
  backup_retention_period = 0     # TODO (step 5)

  apply_immediately = true

  # Lab only: lets Destroy delete the database without taking a final snapshot.
  skip_final_snapshot = true
}

# TODO (step 6): add a read replica named saa-orders-replica for the reporting team.
