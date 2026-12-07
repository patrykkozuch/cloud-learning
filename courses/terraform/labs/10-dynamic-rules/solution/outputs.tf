output "security_group_id" {
  value = aws_security_group.web.id
}

output "rule_ports" {
  value = [for rule in local.ingress_rules : rule.port]
}

output "audit_log_group" {
  value = one(aws_cloudwatch_log_group.audit[*].name)
}
