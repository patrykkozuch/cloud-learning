# The order database, production ready: private, Multi-AZ, encrypted, backed up, with its
# master password managed in Secrets Manager and a read replica for reporting.

resource "aws_security_group" "db" {
  name        = "saa-orders-db"
  description = "Order database"
  vpc_id      = aws_vpc.orders.id
}

resource "aws_vpc_security_group_ingress_rule" "db_postgres" {
  security_group_id            = aws_security_group.db.id
  description                  = "PostgreSQL from the application servers"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.app.id
}

resource "aws_db_instance" "orders" {
  identifier     = "saa-orders-db"
  engine         = "postgres"
  engine_version = "16"
  instance_class = "db.t4g.micro"

  allocated_storage     = 20
  max_allocated_storage = 100
  storage_type          = "gp3"
  storage_encrypted     = true

  db_name                     = "orders"
  username                    = "orders_admin"
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.orders.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false

  multi_az                = true
  backup_retention_period = 7
  backup_window           = "03:00-03:30"
  maintenance_window      = "sun:04:00-sun:04:30"
  copy_tags_to_snapshot   = true

  apply_immediately = true

  # Lab only: lets Destroy delete the database without taking a final snapshot.
  skip_final_snapshot = true
}

resource "aws_db_instance" "replica" {
  identifier          = "saa-orders-replica"
  replicate_source_db = aws_db_instance.orders.identifier
  instance_class      = "db.t4g.micro"

  # Inherited from the source; stated here so that Terraform's plan matches it.
  storage_encrypted = true

  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false

  apply_immediately   = true
  skip_final_snapshot = true
}
