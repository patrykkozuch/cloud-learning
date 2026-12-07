output "primary_endpoint" {
  description = "Connection endpoint of the primary database"
  value       = aws_db_instance.orders.address
}

output "replica_endpoint" {
  description = "Connection endpoint of the reporting replica"
  value       = aws_db_instance.replica.address
}

output "master_secret_arn" {
  description = "Secrets Manager secret that holds the master password, once RDS manages it"
  value       = try(aws_db_instance.orders.master_user_secret[0].secret_arn, null)
}
