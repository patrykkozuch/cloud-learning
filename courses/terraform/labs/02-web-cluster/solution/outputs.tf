output "alb_dns_name" {
  description = "The address users connect to"
  value       = aws_lb.web.dns_name
}
