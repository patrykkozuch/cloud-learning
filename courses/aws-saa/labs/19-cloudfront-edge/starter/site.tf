# The marketing site. Last month a teammate put CloudFront in front of the bucket's website
# endpoint, but the bucket is still public, nothing is cached and plain HTTP still works.

resource "aws_s3_bucket" "site" {
  bucket        = "saa-static-site"
  force_destroy = true # Lab only: lets Destroy delete the bucket with its objects.
}

# TODO (step 1): block all public access.
resource "aws_s3_bucket_public_access_block" "site" {
  bucket = aws_s3_bucket.site.id

  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false
}

# TODO (step 6): let only the distribution read the objects.
resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  depends_on = [aws_s3_bucket_public_access_block.site]

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "PublicRead"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.site.arn}/*"
    }]
  })
}

# TODO (step 1): remove website hosting. Its endpoint speaks only HTTP, and CloudFront can't
# sign requests to it.
resource "aws_s3_bucket_website_configuration" "site" {
  bucket = aws_s3_bucket.site.id

  index_document {
    suffix = "index.html"
  }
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

# TODO (step 2): add an origin access control for S3.

data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

resource "aws_cloudfront_distribution" "site" {
  enabled     = true
  comment     = "saa-static-site"
  price_class = "PriceClass_All" # TODO (step 4)

  # TODO (step 3): serve index.html for the root URL.
  # TODO (step 7): attach the web ACL.

  # TODO (step 2): use the bucket's REST endpoint and the origin access control instead.
  origin {
    origin_id   = "site-bucket"
    domain_name = aws_s3_bucket_website_configuration.site.website_endpoint

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "http-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  default_cache_behavior {
    target_origin_id       = "site-bucket"
    viewer_protocol_policy = "allow-all" # TODO (step 3)
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    cache_policy_id        = data.aws_cloudfront_cache_policy.disabled.id # TODO (step 4)
  }

  # TODO (step 5): show /404.html for pages that don't exist.

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}

# TODO (step 7): add an AWS WAF web ACL with a rate limit and AWS managed rules.

output "site_url" {
  value = "https://${aws_cloudfront_distribution.site.domain_name}"
}
