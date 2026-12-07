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
    initial_variant_weight = 1
  }

  # TODO 1: A/B test model v2. Add a second production_variants block named "challenger" that
  # serves aws_sagemaker_model.churn["v2"] on one ml.m5.large instance, and set the weights so
  # the challenger gets 10% of the requests. Weights are relative: 9 and 1 split traffic 90/10.

  # TODO 2: capture requests and responses for monitoring. The emulator doesn't store these
  # settings, so send them only to AWS with a dynamic block:
  #   dynamic "data_capture_config" {
  #     for_each = var.deploy_to_aws ? [1] : []
  #     content { ... }
  #   }
  # Inside content: enable_capture = true, capture 20% of requests
  # (initial_sampling_percentage), write to "s3://<artifact bucket>/data-capture/churn", and add
  # two capture_options blocks, one with capture_mode = "Input" and one with "Output".
}

# --------------------------------------------------------------------------- serverless

# For the internal dashboard: a few requests an hour, and a cold start is acceptable.
resource "aws_sagemaker_endpoint_configuration" "serverless" {
  name = "churn-serverless"

  production_variants {
    variant_name = "AllTraffic"
    model_name   = aws_sagemaker_model.churn["v1"].name

    # TODO 3: this dashboard sends a few requests an hour, so paying for an instance around the
    # clock is waste. Replace the instance type and count with a serverless_config block:
    # 2048 MB of memory (memory_size_in_mb) and at most 10 concurrent requests (max_concurrency).
    instance_type          = "ml.m5.large"
    initial_instance_count = 1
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

  # TODO 4: make this an asynchronous endpoint configuration with an async_inference_config
  # block. In output_config: s3_output_path "s3://<artifact bucket>/async-results/" and a
  # notification_config that sends both success_topic and error_topic to
  # aws_sns_topic.async_results. In client_config: max_concurrent_invocations_per_instance = 4.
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
  # TODO 5a: keep at least 2 instances (min_capacity) and allow up to 6 (max_capacity).
  min_capacity = 1
  max_capacity = 1
}

# TODO 5b: add an aws_appautoscaling_policy "champion" (with the same count) of policy_type
# "TargetTrackingScaling" for the target above (reuse its service_namespace, resource_id and
# scalable_dimension). In target_tracking_scaling_policy_configuration: target_value = 700,
# scale_out_cooldown = 60, scale_in_cooldown = 300, and a predefined_metric_specification with
# predefined_metric_type = "SageMakerVariantInvocationsPerInstance".

output "artifact_bucket" {
  value = aws_s3_bucket.artifacts.id
}

output "endpoint_configurations" {
  value = [aws_sagemaker_endpoint_configuration.ab_test.name, aws_sagemaker_endpoint_configuration.serverless.name]
}
