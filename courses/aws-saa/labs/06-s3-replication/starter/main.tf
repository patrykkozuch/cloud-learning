# Order exports land in the primary bucket, in us-east-1 (done for you).
resource "aws_s3_bucket" "primary" {
  bucket = "saa-orders-primary"

  # Lab only: lets Destroy delete the bucket even if it still holds objects.
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "primary" {
  bucket = aws_s3_bucket.primary.id

  versioning_configuration {
    status = "Enabled"
  }
}

# 1. The disaster recovery bucket, in us-west-2 (done for you). `provider = aws.dr` picks
#    the second provider configuration in providers.tf. A bucket cannot move between
#    Regions later: changing this means a new bucket.
resource "aws_s3_bucket" "dr" {
  provider      = aws.dr
  bucket        = "saa-orders-dr"
  force_destroy = true
}

# 2. TODO: replication needs versioning on the destination bucket too.
#    Every resource that configures the DR bucket needs `provider = aws.dr` as well.

# 3. The role that S3 assumes to copy objects.
data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]

    # TODO: who assumes this role? (A principals block.)
  }
}

resource "aws_iam_role" "replication" {
  name               = "saa-orders-replication"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

data "aws_iam_policy_document" "replication" {
  # Read the replication rules and list the source bucket.
  statement {
    actions   = ["s3:GetReplicationConfiguration", "s3:ListBucket"]
    resources = [aws_s3_bucket.primary.arn]
  }

  # Read every version of the source objects, with their ACLs and tags.
  statement {
    actions = [
      "s3:GetObjectVersionForReplication",
      "s3:GetObjectVersionAcl",
      "s3:GetObjectVersionTagging",
    ]
    resources = ["${aws_s3_bucket.primary.arn}/*"]
  }

  # TODO: write copies, delete markers and tags into the DR bucket's objects
  #       (s3:ReplicateObject, s3:ReplicateDelete, s3:ReplicateTags). Nothing more.
}

resource "aws_iam_role_policy" "replication" {
  name   = "replicate-orders"
  role   = aws_iam_role.replication.id
  policy = data.aws_iam_policy_document.replication.json
}

# 4. The replication rule, on the source bucket.
resource "aws_s3_bucket_replication_configuration" "orders" {
  bucket = aws_s3_bucket.primary.id
  role   = aws_iam_role.replication.arn

  rule {
    id       = "exports-to-dr"
    status   = "Enabled"
    priority = 1

    # TODO: replicate only objects whose key starts with exports/ (a filter block).

    # TODO: deleting an export in the primary bucket hides it in the DR bucket too
    #       (delete_marker_replication).

    destination {
      bucket = aws_s3_bucket.dr.arn

      # TODO: store the copies in Standard-IA.
      # TODO: 99.99% of objects within 15 minutes, with replication metrics
      #       (replication_time and metrics blocks, 15 minutes each).
    }
  }

  # Replication can only be configured once both buckets are versioned.
  # TODO: add the DR bucket's versioning resource here.
  depends_on = [aws_s3_bucket_versioning.primary]
}
