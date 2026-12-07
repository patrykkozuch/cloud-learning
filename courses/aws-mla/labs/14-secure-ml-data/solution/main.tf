# Lock down the fraud team's training data: a customer managed key, a private bucket that
# refuses insecure and wrongly encrypted requests, a training role that can touch only what a
# training job needs, a data scientist role that can only start isolated, encrypted jobs in
# private subnets, and a private network whose S3 endpoint reaches only this bucket.

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region
}

# --------------------------------------------------------------------------- 1. the key

resource "aws_kms_key" "training_data" {
  description             = "Fraud training data and model artifacts"
  enable_key_rotation     = true
  deletion_window_in_days = 7
}

resource "aws_kms_alias" "training_data" {
  name          = "alias/fraud-training-data"
  target_key_id = aws_kms_key.training_data.key_id
}

# --------------------------------------------------------------------------- 2. the bucket

resource "aws_s3_bucket" "training_data" {
  bucket        = "fraud-training-data"
  force_destroy = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "training_data" {
  bucket = aws_s3_bucket.training_data.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.training_data.arn
    }
    # An S3 Bucket Key cuts the number of KMS requests, and their cost, for busy buckets.
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "training_data" {
  bucket                  = aws_s3_bucket.training_data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "training_data" {
  bucket = aws_s3_bucket.training_data.id

  versioning_configuration {
    status = "Enabled"
  }
}

# --------------------------------------------------------------------------- 3. the bucket policy

data "aws_iam_policy_document" "bucket" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.training_data.arn, "${aws_s3_bucket.training_data.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  # Uploads without an encryption header get the bucket's default SSE-KMS encryption. Uploads
  # that ask for something else, such as SSE-S3 (AES256), are refused.
  statement {
    sid       = "DenyOtherEncryption"
    effect    = "Deny"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.training_data.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Null"
      variable = "s3:x-amz-server-side-encryption"
      values   = ["false"]
    }

    condition {
      test     = "StringNotEquals"
      variable = "s3:x-amz-server-side-encryption"
      values   = ["aws:kms"]
    }
  }
}

resource "aws_s3_bucket_policy" "training_data" {
  bucket = aws_s3_bucket.training_data.id
  policy = data.aws_iam_policy_document.bucket.json

  depends_on = [aws_s3_bucket_public_access_block.training_data]
}

# --------------------------------------------------------------------------- 4. the training role

data "aws_iam_policy_document" "sagemaker_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "training" {
  name               = "fraud-training"
  assume_role_policy = data.aws_iam_policy_document.sagemaker_trust.json
}

data "aws_iam_policy_document" "training" {
  statement {
    sid       = "ReadTrainingData"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.training_data.arn}/training/*"]
  }

  statement {
    sid       = "ListTrainingData"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.training_data.arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["training/*"]
    }
  }

  statement {
    sid       = "WriteModels"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.training_data.arn}/models/*"]
  }

  statement {
    sid       = "UseTheDataKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.training_data.arn]
  }

  statement {
    sid       = "WriteTrainingLogs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${local.region}:${local.account_id}:log-group:/aws/sagemaker/TrainingJobs:*"]
  }
}

resource "aws_iam_role_policy" "training" {
  name   = "fraud-training-data"
  role   = aws_iam_role.training.id
  policy = data.aws_iam_policy_document.training.json
}

# --------------------------------------------------------------------------- 5. the network

resource "aws_vpc" "ml" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "ml-private"
  }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.ml.id
  cidr_block        = cidrsubnet(aws_vpc.ml.cidr_block, 8, count.index)
  availability_zone = ["${local.region}a", "${local.region}b"][count.index]

  tags = {
    Name = "ml-private-${count.index + 1}"
  }
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.ml.id

  tags = {
    Name = "ml-private"
  }
}

resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}

# The gateway endpoint gives the private subnets a route to S3 without the internet; its policy
# limits what can be reached through it to the training bucket.
data "aws_iam_policy_document" "s3_endpoint" {
  statement {
    actions   = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"]
    resources = [aws_s3_bucket.training_data.arn, "${aws_s3_bucket.training_data.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }
  }
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.ml.id
  service_name      = "com.amazonaws.${local.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
  policy            = data.aws_iam_policy_document.s3_endpoint.json

  tags = {
    Name = "ml-private-s3"
  }
}

# --------------------------------------------------------------------------- 6. the data scientist role

data "aws_iam_policy_document" "account_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }
}

resource "aws_iam_role" "data_scientist" {
  name               = "fraud-data-scientist"
  assume_role_policy = data.aws_iam_policy_document.account_trust.json
}

data "aws_iam_policy_document" "data_scientist" {
  statement {
    sid       = "TrainIsolatedEncryptedAndPrivate"
    actions   = ["sagemaker:CreateTrainingJob"]
    resources = ["arn:aws:sagemaker:${local.region}:${local.account_id}:training-job/*"]

    condition {
      test     = "Bool"
      variable = "sagemaker:NetworkIsolation"
      values   = ["true"]
    }

    condition {
      test     = "Null"
      variable = "sagemaker:VpcSubnets"
      values   = ["false"]
    }

    condition {
      test     = "ForAllValues:StringEquals"
      variable = "sagemaker:VpcSubnets"
      values   = aws_subnet.private[*].id
    }

    condition {
      test     = "StringEquals"
      variable = "sagemaker:VolumeKmsKey"
      values   = [aws_kms_key.training_data.arn]
    }
  }

  statement {
    sid       = "PassOnlyTheTrainingRole"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.training.arn]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "data_scientist" {
  name   = "fraud-training-jobs"
  role   = aws_iam_role.data_scientist.id
  policy = data.aws_iam_policy_document.data_scientist.json
}

output "key_arn" {
  value = aws_kms_key.training_data.arn
}

output "private_subnet_ids" {
  value = aws_subnet.private[*].id
}
