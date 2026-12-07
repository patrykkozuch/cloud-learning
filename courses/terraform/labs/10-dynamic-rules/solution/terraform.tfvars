environment = "dev"

ingress_rules = {
  http  = { port = 80, cidr_blocks = ["0.0.0.0/0"] }
  https = { port = 443, cidr_blocks = ["0.0.0.0/0"] }
  ssh   = { port = 22, cidr_blocks = ["10.0.0.0/8"] }
}
