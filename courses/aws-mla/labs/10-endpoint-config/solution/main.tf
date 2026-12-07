# Hosting for the churn model: two model versions, an A/B test configuration, a serverless
# configuration and an asynchronous configuration, plus the endpoint and its auto scaling.

variable "deploy_to_aws" {
  description = <<-EOT
    Create the endpoint, its auto scaling and the settings the emulator can't store (data
    capture and asynchronous inference). Leave it false in the lab: the emulator can't run
    endpoints. The checks inspect the plan with deploy_to_aws = true instead.
  EOT
  type        = bool
  default     = false
}

# --------------------------------------------------------------------------- artifacts and role

resource "aws_s3_bucket" "artifacts" {
  bucket        = "ml-model-artifacts"
  force_destroy = true
}

resource "aws_s3_object" "model" {
  for_each = toset(["v1", "v2"])
  bucket   = aws_s3_bucket.artifacts.id
  key      = "models/churn/${each.key}/model.tar.gz"
  source   = "${path.module}/model-${each.key}.tar.gz"
  etag     = filemd5("${path.module}/model-${each.key}.tar.gz")
}

data "aws_iam_policy_document" "sagemaker_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "inference" {
  name               = "churn-inference"
  assume_role_policy = data.aws_iam_policy_document.sagemaker_trust.json
}

data "aws_iam_policy_document" "inference" {
  statement {
    sid       = "ReadModelArtifacts"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.artifacts.arn}/models/*"]
  }
  statement {
    sid       = "WriteCapturedDataAndAsyncResults"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.artifacts.arn}/data-capture/*", "${aws_s3_bucket.artifacts.arn}/async-results/*"]
  }
  statement {
    sid       = "NotifyAsyncResults"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.async_results.arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "cloudwatch:PutMetricData"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "inference" {
  name   = "churn-inference"
  role   = aws_iam_role.inference.id
  policy = data.aws_iam_policy_document.inference.json
}

# --------------------------------------------------------------------------- models

# The built-in XGBoost algorithm image for this Region; no account IDs to look up by hand.
data "aws_sagemaker_prebuilt_ecr_image" "xgboost" {
  repository_name = "sagemaker-xgboost"
  image_tag       = "1.7-1"
}

resource "aws_sagemaker_model" "churn" {
  for_each           = aws_s3_object.model
  name               = "churn-xgb-${each.key}"
  execution_role_arn = aws_iam_role.inference.arn

  primary_container {
    image          = data.aws_sagemaker_prebuilt_ecr_image.xgboost.registry_path
    model_data_url = "s3://${aws_s3_bucket.artifacts.id}/${each.value.key}"
  }
}

# --------------------------------------------------------------------------- real-time A/B test

resource "aws_sagemaker_endpoint_configuration" "ab_test" {
  name = "churn-ab-test"

  production_variants {
    variant_name           = "champion"
    model_name             = aws_sagemaker_model.churn["v1"].name
    instance_type          = "ml.m5.large"
    initial_instance_count = 2
    initial_variant_weight = 9
  }

  # The challenger gets 10% of the traffic: weights are relative, so 9 and 1 split 90/10.
  production_variants {
    variant_name           = "challenger"
    model_name             = aws_sagemaker_model.churn["v2"].name
    instance_type          = "ml.m5.large"
    initial_instance_count = 1
    initial_variant_weight = 1
  }

  # Capture requests and responses for monitoring. The emulator doesn't store these settings,
  # so they're only sent when deploying to AWS.
  dynamic "data_capture_config" {
    for_each = var.deploy_to_aws ? [1] : []
    content {
      enable_capture              = true
      initial_sampling_percentage = 20
      destination_s3_uri          = "s3://${aws_s3_bucket.artifacts.id}/data-capture/churn"
      capture_options {
        capture_mode = "Input"
      }
      capture_options {
        capture_mode = "Output"
      }
    }
  }
}

# --------------------------------------------------------------------------- serverless

# For the internal dashboard: a few requests an hour, and a cold start is acceptable.
resource "aws_sagemaker_endpoint_configuration" "serverless" {
  name = "churn-serverless"

  production_variants {
    variant_name = "AllTraffic"
    model_name   = aws_sagemaker_model.churn["v1"].name

    serverless_config {
      memory_size_in_mb = 2048
      max_concurrency   = 10
    }
  }
}

# --------------------------------------------------------------------------- asynchronous

resource "aws_sns_topic" "async_results" {
  name = "churn-async-results"
}

# For nightly portfolio scoring requests with large payloads: queue them, write results to S3,
# and notify through SNS. The emulator can't store asynchronous settings, so AWS only.
resource "aws_sagemaker_endpoint_configuration" "async" {
  count = var.deploy_to_aws ? 1 : 0
  name  = "churn-async"

  production_variants {
    variant_name           = "AllTraffic"
    model_name             = aws_sagemaker_model.churn["v1"].name
    instance_type          = "ml.m5.xlarge"
    initial_instance_count = 1
  }

  async_inference_config {
    output_config {
      s3_output_path = "s3://${aws_s3_bucket.artifacts.id}/async-results/"
      notification_config {
        success_topic = aws_sns_topic.async_results.arn
        error_topic   = aws_sns_topic.async_results.arn
      }
    }
    client_config {
      max_concurrent_invocations_per_instance = 4
    }
  }
}

# --------------------------------------------------------------------------- endpoint and scaling

resource "aws_sagemaker_endpoint" "churn" {
  count                = var.deploy_to_aws ? 1 : 0
  name                 = "churn"
  endpoint_config_name = aws_sagemaker_endpoint_configuration.ab_test.name
}

resource "aws_appautoscaling_target" "champion" {
  count              = var.deploy_to_aws ? 1 : 0
  service_namespace  = "sagemaker"
  resource_id        = "endpoint/${aws_sagemaker_endpoint.churn[0].name}/variant/champion"
  scalable_dimension = "sagemaker:variant:DesiredInstanceCount"
  min_capacity       = 2
  max_capacity       = 6
}

# Keep each instance near 700 invocations a minute; add capacity quickly, remove it slowly.
resource "aws_appautoscaling_policy" "champion" {
  count              = var.deploy_to_aws ? 1 : 0
  name               = "churn-champion-invocations"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.champion[0].service_namespace
  resource_id        = aws_appautoscaling_target.champion[0].resource_id
  scalable_dimension = aws_appautoscaling_target.champion[0].scalable_dimension

  target_tracking_scaling_policy_configuration {
    target_value       = 700
    scale_out_cooldown = 60
    scale_in_cooldown  = 300

    predefined_metric_specification {
      predefined_metric_type = "SageMakerVariantInvocationsPerInstance"
    }
  }
}

output "artifact_bucket" {
  value = aws_s3_bucket.artifacts.id
}

output "endpoint_configurations" {
  value = [aws_sagemaker_endpoint_configuration.ab_test.name, aws_sagemaker_endpoint_configuration.serverless.name]
}
