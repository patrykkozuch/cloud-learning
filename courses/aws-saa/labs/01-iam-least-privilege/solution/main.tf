# The bucket the function reads reports from (done for you).
resource "aws_s3_bucket" "reports" {
  bucket = "reports-bucket"
}

# 1. Trust policy: who may assume the role?
data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "reader" {
  name               = "report-reader"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

# 2. Permission policy: what may the role do once assumed?
data "aws_iam_policy_document" "read_reports" {
  statement {
    sid       = "ListTheBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.reports.arn]
  }

  statement {
    sid       = "ReadReports"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.reports.arn}/*"]
  }
}

# 3. Attach the permission policy to the role.
resource "aws_iam_role_policy" "read_reports" {
  name   = "read-reports"
  role   = aws_iam_role.reader.id
  policy = data.aws_iam_policy_document.read_reports.json
}
