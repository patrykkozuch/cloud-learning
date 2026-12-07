# The worker fleet's building blocks (done for you).

# Jobs arrive in this queue; a worker deletes a message only after finishing the job.
resource "aws_sqs_queue" "jobs" {
  name                       = "saa-render-jobs"
  visibility_timeout_seconds = 900
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_launch_template" "workers" {
  name          = "saa-workers"
  image_id      = data.aws_ssm_parameter.al2023.value
  instance_type = "c7i.large"

  metadata_options {
    http_tokens = "required"
  }

  # The render worker is baked into the AMI; it polls the queue given here.
  user_data = base64encode("#!/bin/bash\nRENDER_QUEUE=${aws_sqs_queue.jobs.url} systemctl start render-worker\n")
}

# Your work goes here: see the README for the requirements.
