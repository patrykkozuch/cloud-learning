# The worker fleet's building blocks.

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

# ---------------------------------------------------------------- the fleet

resource "aws_autoscaling_group" "workers" {
  name                = "saa-workers"
  min_size            = 1
  max_size            = 20
  vpc_zone_identifier = data.aws_subnets.default.ids # every AZ in the Region

  # Replace Spot instances proactively when EC2 signals an elevated risk of interruption.
  capacity_rebalance = true

  mixed_instances_policy {
    instances_distribution {
      on_demand_base_capacity                  = 1 # one worker that is never interrupted
      on_demand_percentage_above_base_capacity = 0 # everything else on Spot
      spot_allocation_strategy                 = "price-capacity-optimized"
    }

    launch_template {
      launch_template_specification {
        launch_template_id = aws_launch_template.workers.id
        version            = "$Latest"
      }

      # Similar-sized types from several families: more Spot pools to choose from.
      override {
        instance_type = "c7i.large"
      }
      override {
        instance_type = "c6i.large"
      }
      override {
        instance_type = "c7a.large"
      }
      override {
        instance_type = "c6a.large"
      }
      override {
        instance_type = "m7i.large"
      }
    }
  }

  lifecycle {
    # Scheduled actions change the size; Terraform should not change it back.
    ignore_changes = [desired_capacity, min_size, max_size]
  }
}

# Give a worker up to two minutes to hand its current job back before it terminates.
resource "aws_autoscaling_lifecycle_hook" "drain" {
  name                   = "saa-workers-drain"
  autoscaling_group_name = aws_autoscaling_group.workers.name
  lifecycle_transition   = "autoscaling:EC2_INSTANCE_TERMINATING"
  heartbeat_timeout      = 120
  default_result         = "CONTINUE"
}

# ---------------------------------------------------------------- the schedule (times in UTC)

resource "aws_autoscaling_schedule" "night_shift" {
  scheduled_action_name  = "night-shift"
  autoscaling_group_name = aws_autoscaling_group.workers.name
  recurrence             = "0 22 * * *"
  min_size               = 2
  max_size               = 20
  desired_capacity       = 10
}

resource "aws_autoscaling_schedule" "day_shift" {
  scheduled_action_name  = "day-shift"
  autoscaling_group_name = aws_autoscaling_group.workers.name
  recurrence             = "0 6 * * *"
  min_size               = 1
  max_size               = 4
  desired_capacity       = 1
}
