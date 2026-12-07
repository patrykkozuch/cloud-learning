# Challenge: lock down the fraud team's training data. The requirements are in the
# instructions; the checks look for these names:
#
#   KMS key alias       alias/fraud-training-data
#   S3 bucket           fraud-training-data
#   Training role       fraud-training
#   VPC (Name tag)      ml-private
#   Data scientist role fraud-data-scientist
#
# data "aws_caller_identity" "current" {} gives you the account ID for ARNs.
