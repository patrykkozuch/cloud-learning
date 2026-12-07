# The marketing site: a private bucket that only CloudFront can read, served over HTTPS from
# edge locations and protected by AWS WAF.

resource "aws_s3_bucket" "site" {
  bucket        = "saa-static-site"
  force_destroy = true # Lab only: lets Destroy delete the bucket with its objects.
}

resource "aws_s3_bucket_public_access_block" "site" {
  bucket = aws_s3_bucket.site.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "pages" {
  for_each = {
    "index.html" = "<h1>Welcome to the shop</h1>"
    "404.html"   = "<h1>Page not found</h1>"
  }

  bucket       = aws_s3_bucket.site.id
  key          = each.key
  content      = each.value
  content_type = "text/html"
}

# CloudFront signs its requests to S3 with SigV4, so the bucket can stay private.
resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "saa-static-site"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_cloudfront_cache_policy" "optimized" {
  name = "Managed-CachingOptimized"
}

resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  comment             = "saa-static-site"
  default_root_object = "index.html"
  price_class         = "PriceClass_100" # North America and Europe edge locations only
  web_acl_id          = aws_wafv2_web_acl.site.arn

  origin {
    origin_id                = "site-bucket"
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }

  default_cache_behavior {
    target_origin_id       = "site-bucket"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    cache_policy_id        = data.aws_cloudfront_cache_policy.optimized.id
    compress               = true
  }

  # Without s3:ListBucket, S3 answers 403 for missing objects: show the 404 page instead.
  custom_error_response {
    error_code            = 403
    response_code         = 404
    response_page_path    = "/404.html"
    error_caching_min_ttl = 60
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

# Only this distribution may read the site's objects.
resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  depends_on = [aws_s3_bucket_public_access_block.site]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "CloudFrontRead"
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.site.arn}/*"
      Condition = {
        StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.site.arn }
      }
    }]
  })
}

resource "aws_wafv2_web_acl" "site" {
  name  = "saa-static-site"
  scope = "CLOUDFRONT"

  default_action {
    allow {}
  }

  # Block any single IP address that sends more than 1,000 requests in 5 minutes.
  rule {
    name     = "rate-limit"
    priority = 1

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = 1000
        aggregate_key_type = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-limit"
      sampled_requests_enabled   = true
    }
  }

  # AWS's managed rules for common web exploits (OWASP Top 10 style attacks).
  rule {
    name     = "aws-common"
    priority = 2

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesCommonRuleSet"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-common"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "saa-static-site"
    sampled_requests_enabled   = true
  }
}

output "site_url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
}
