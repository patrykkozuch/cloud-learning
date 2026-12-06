# The bucket the function reads reports from (done for you).
resource "aws_s3_bucket" "reports" {
  bucket = "reports-bucket"
}

# 1. Trust policy: who may assume the role?
data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]

    # TODO: a principals block that allows only the Lambda service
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
    resources = [] # TODO: the bucket's ARN
  }

  # TODO: a second statement that allows s3:GetObject on the objects in the bucket
}

# 3. TODO: attach the permission policy to the role with an aws_iam_role_policy
#    resource named "read-reports".
