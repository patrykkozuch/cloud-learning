# The capstone: read the requirements in the lab instructions, then build it.
#
# Suggested layout:
#   backend.tf         the S3 backend
#   variables.tf       name, environments and release
#   main.tf            this file: module "events", once per environment
#   outputs.tf         topic_arns, queue_urls and release
#   modules/events/    the module
#   tests/             terraform test files
