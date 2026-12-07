# How version 1's addresses map to version 2. Keep these blocks until every copy of this
# configuration (every environment, every teammate) has applied them.

moved {
  from = aws_sqs_queue.q1
  to   = module.queue["orders"].aws_sqs_queue.this
}

moved {
  from = aws_sqs_queue.q2
  to   = module.queue["payments"].aws_sqs_queue.this
}

moved {
  from = aws_ssm_parameter.url[0]
  to   = aws_ssm_parameter.url["orders"]
}

moved {
  from = aws_ssm_parameter.url[1]
  to   = aws_ssm_parameter.url["payments"]
}

# Stop managing the bucket, but leave it in place for the reporting team.
removed {
  from = aws_s3_bucket.legacy

  lifecycle {
    destroy = false
  }
}
