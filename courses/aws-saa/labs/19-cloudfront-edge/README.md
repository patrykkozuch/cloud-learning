# Put a static site behind CloudFront and AWS WAF

The shop's marketing site is a few HTML files in the bucket `saa-static-site`. Last month a
teammate put a CloudFront distribution in front of the bucket's **website endpoint** so that the
site would load faster in Europe. It didn't help much: caching is turned off, so every request
still goes to S3 in us-east-1. Worse, the bucket is still public, so people and bots can skip
CloudFront entirely, and the site still answers plain HTTP. Finish the job.

| # | Requirement |
|---|---|
| 1 | The bucket is private: Block Public Access is on and website hosting is off |
| 2 | CloudFront reads the bucket through its REST endpoint, signing each request with an **origin access control** (OAC) |
| 3 | Viewers who type `http://` are redirected to HTTPS, and the root URL serves `index.html` |
| 4 | Edge locations cache the files with the managed **CachingOptimized** policy and serve them compressed. All customers are in North America and Europe, so the site uses only the edge locations there |
| 5 | A page that doesn't exist shows `/404.html` with status 404 |
| 6 | The bucket policy lets **only this distribution** read the objects |
| 7 | AWS WAF blocks any IP address that sends more than 1,000 requests in 5 minutes, and blocks common web exploits with the AWS managed rule group `AWSManagedRulesCommonRuleSet` |

```mermaid
flowchart LR
  users((Viewers)) -->|HTTPS| edge[CloudFront edge locations<br/>cache, compress]
  waf[AWS WAF<br/>rate limit + managed rules] --- edge
  edge -->|SigV4-signed with OAC| s3[(saa-static-site<br/>private bucket)]
  users -. direct requests denied .-x s3
```

Complete the **TODOs** in `site.tf`, then **Init**, **Apply** and **Run checks**:

1. Turn on all four Block Public Access settings and delete the
   `aws_s3_bucket_website_configuration` resource.
2. Add an `aws_cloudfront_origin_access_control` with
   `origin_access_control_origin_type = "s3"`, `signing_behavior = "always"` and
   `signing_protocol = "sigv4"`. In the distribution's `origin`, use
   `aws_s3_bucket.site.bucket_regional_domain_name` as the domain, set
   `origin_access_control_id`, and remove `custom_origin_config`.
3. Set `viewer_protocol_policy` and `default_root_object`.
4. Look up the managed `Managed-CachingOptimized` cache policy with a data source, use it in the
   default cache behavior with `compress = true`, and pick the `price_class` that covers only
   North America and Europe (`PriceClass_100`).
5. Add a `custom_error_response`. With OAC and no `s3:ListBucket` permission, S3 answers
   **403** (not 404) for a key that doesn't exist:

   ```hcl
   custom_error_response {
     error_code            = 403
     response_code         = 404
     response_page_path    = "/404.html"
     error_caching_min_ttl = 60
   }
   ```

6. Replace the public statement in the bucket policy with one for the CloudFront service
   principal, limited to this distribution:

   ```hcl
   Principal = { Service = "cloudfront.amazonaws.com" }
   Action    = "s3:GetObject"
   Resource  = "${aws_s3_bucket.site.arn}/*"
   Condition = {
     StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.site.arn }
   }
   ```

7. Add an `aws_wafv2_web_acl` with `scope = "CLOUDFRONT"` (web ACLs for CloudFront live in
   us-east-1), `default_action { allow {} }` and two rules: a `rate_based_statement` with
   `limit = 1000` and `aggregate_key_type = "IP"` and the action `block {}`, and a
   `managed_rule_group_statement` (vendor `AWS`). Every rule and the web ACL itself need a
   `visibility_config` block. Attach the web ACL with `web_acl_id = aws_wafv2_web_acl.site.arn`
   on the distribution.

:::note About the emulator
The emulator stores the distribution, the origin access control and the web ACL, but it doesn't
serve the site through CloudFront and doesn't enforce bucket policies, so you can't watch a
direct request to S3 get denied here. On AWS, every change to a distribution takes a few minutes
to deploy to all edge locations, and AWS WAF charges per web ACL, per rule and per million
requests.
:::

**Explore:**

- Why can't an origin access control sign requests to the S3 **website** endpoint? If you needed
  redirects such as `/about` → `/about/index.html`, what could you run at the edge instead?
- Add an Application Load Balancer origin for `/api/*` with an `ordered_cache_behavior`. Which
  managed cache policy and origin request policy would you give it, and why?
- To serve the site at `www.example.com`, which certificate do you need and in which Region?
  Which Route 53 record type points the name at the distribution?
