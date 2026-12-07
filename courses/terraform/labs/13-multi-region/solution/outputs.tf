output "regions" {
  value = {
    home = data.aws_region.current.region
    eu   = data.aws_region.eu.region
  }
}
