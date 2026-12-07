"""Checks for the CloudFront edge lab.

Usage: check.py private|oac|bucket-policy|https|caching|errors|waf
"""

import json
import sys

from botocore.exceptions import ClientError

from cloudlearn.checks import aws, expect, fail

BUCKET = "saa-static-site"
OPTIMIZED = "Managed-CachingOptimized"

s3 = aws("s3")
cf = aws("cloudfront")


def distribution():
    """The distribution whose origin is the site bucket, with its full configuration."""
    for page in cf.get_paginator("list_distributions").paginate():
        for summary in page["DistributionList"].get("Items", []):
            for origin in summary["Origins"]["Items"]:
                if origin["DomainName"].split(".")[0] == BUCKET:
                    return cf.get_distribution(Id=summary["Id"])["Distribution"]
    fail(f"No CloudFront distribution uses the {BUCKET} bucket as its origin. Run Apply and fix any errors it "
         "reports.")


def site_origin(config):
    return next(o for o in config["Origins"]["Items"] if o["DomainName"].split(".")[0] == BUCKET)


def statements():
    try:
        policy = json.loads(s3.get_bucket_policy(Bucket=BUCKET)["Policy"])
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchBucketPolicy", "NoSuchBucket"):
            return []
        raise
    found = policy.get("Statement", [])
    return found if isinstance(found, list) else [found]


def as_list(value):
    return value if isinstance(value, list) else [value]


def is_public(statement):
    principal = statement.get("Principal")
    anyone = principal == "*" or (isinstance(principal, dict) and "*" in as_list(principal.get("AWS", [])))
    return statement.get("Effect") == "Allow" and anyone and not statement.get("Condition")


def source_arns(statement):
    """The values of an AWS:SourceArn condition, whatever the operator and key case."""
    found = []
    for operator, conditions in statement.get("Condition", {}).items():
        if operator in ("StringEquals", "ArnEquals", "ArnLike", "StringLike"):
            for key, value in conditions.items():
                if key.lower() == "aws:sourcearn":
                    found.extend(as_list(value))
    return found


step = sys.argv[1]

if step == "private":
    try:
        block = s3.get_public_access_block(Bucket=BUCKET)["PublicAccessBlockConfiguration"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchBucket":
            fail(f"The bucket {BUCKET} does not exist. Run Apply and fix any errors it reports.")
        block = {}
    off = [name for name in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")
           if not block.get(name)]
    expect(not off, f"Block Public Access is off for {', '.join(off)} on {BUCKET}. Turn on all four settings.")
    expect(not any(is_public(s) for s in statements()), "The bucket policy still lets anyone read the objects, so "
           "people and bots can skip CloudFront (and AWS WAF) by going straight to S3.")
    try:
        s3.get_bucket_website(Bucket=BUCKET)
        fail("Static website hosting is still on. Its endpoint speaks only HTTP and CloudFront can't sign requests "
             "to it, so remove aws_s3_bucket_website_configuration.")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NoSuchWebsiteConfiguration":
            raise
    print(f"{BUCKET} is private: no public policy, no website endpoint, Block Public Access on")

elif step == "oac":
    origin = site_origin(distribution()["DistributionConfig"])
    expect("s3-website" not in origin["DomainName"], f"The origin is the website endpoint {origin['DomainName']}, "
           "which CloudFront treats as a public HTTP server. Use aws_s3_bucket.site.bucket_regional_domain_name.")
    expect(not origin.get("S3OriginConfig", {}).get("OriginAccessIdentity"), "The origin uses a legacy origin "
           "access identity (OAI). Use an origin access control (OAC) instead.")
    oac_id = origin.get("OriginAccessControlId")
    expect(oac_id, "The origin has no origin access control, so CloudFront sends unsigned requests that a private "
           "bucket rejects. Set origin_access_control_id.")
    oac = cf.get_origin_access_control(Id=oac_id)["OriginAccessControl"]["OriginAccessControlConfig"]
    expect(oac["OriginAccessControlOriginType"] == "s3", f"The origin access control is for "
           f"{oac['OriginAccessControlOriginType']} origins; this origin is an S3 bucket.")
    expect(oac["SigningBehavior"] == "always" and oac["SigningProtocol"] == "sigv4", "Set the origin access "
           "control to sign every request (signing_behavior = \"always\", signing_protocol = \"sigv4\").")
    print(f"CloudFront signs its requests to {origin['DomainName']} with origin access control {oac['Name']}")

elif step == "bucket-policy":
    arn = distribution()["ARN"]
    found = statements()
    expect(found, "The bucket has no policy, so S3 denies CloudFront's signed requests. Allow "
           "cloudfront.amazonaws.com to call s3:GetObject.")
    expect(not any(is_public(s) for s in found), "The bucket policy still has a statement that lets anyone read "
           "the objects. Remove it.")
    cloudfront = [s for s in found if s.get("Effect") == "Allow"
                  and isinstance(s.get("Principal"), dict)
                  and "cloudfront.amazonaws.com" in as_list(s["Principal"].get("Service", []))]
    expect(cloudfront, "No statement allows the CloudFront service principal (cloudfront.amazonaws.com) to read "
           "the objects.")
    statement = cloudfront[0]
    expect("s3:GetObject" in as_list(statement.get("Action", [])), "The CloudFront statement must allow "
           "s3:GetObject (and nothing more is needed to serve files).")
    expect(f"arn:aws:s3:::{BUCKET}/*" in as_list(statement.get("Resource", [])), f"The CloudFront statement must "
           f"cover the objects (arn:aws:s3:::{BUCKET}/*).")
    arns = source_arns(statement)
    expect(arns, "The CloudFront statement has no condition, so any distribution, in any AWS account, could read "
           "the bucket. Add a StringEquals condition on AWS:SourceArn with this distribution's ARN.")
    expect(arns == [arn], f"The AWS:SourceArn condition allows {arns}; it should allow only {arn}.")
    print(f"Only distribution {arn.split('/')[-1]} can read the objects")

elif step == "https":
    config = distribution()["DistributionConfig"]
    policy = config["DefaultCacheBehavior"]["ViewerProtocolPolicy"]
    expect(policy != "https-only", "The viewer protocol policy is https-only, which refuses people who type "
           "http://. Use redirect-to-https to send them to HTTPS instead.")
    expect(policy == "redirect-to-https", f"The viewer protocol policy is {policy}. Use redirect-to-https, so "
           "people who type http:// are sent to HTTPS instead of getting the page unencrypted.")
    root = config.get("DefaultRootObject")
    expect(root == "index.html", "Requests for the site's root URL return an error, because the distribution has "
           "no default root object. Set default_root_object = \"index.html\".")
    print("Viewers are redirected to HTTPS and the root URL serves index.html")

elif step == "caching":
    config = distribution()["DistributionConfig"]
    behavior = config["DefaultCacheBehavior"]
    policies = cf.list_cache_policies(Type="managed")["CachePolicyList"].get("Items", [])
    names = {p["CachePolicy"]["Id"]: p["CachePolicy"]["CachePolicyConfig"]["Name"] for p in policies}
    current = names.get(behavior.get("CachePolicyId"), behavior.get("CachePolicyId") or "no cache policy")
    expect(current == OPTIMIZED, f"The default behavior uses {current}. Use {OPTIMIZED}, so edge locations "
           "keep copies of the files and most requests never reach S3.")
    expect(behavior.get("Compress"), "Set compress = true, so CloudFront serves gzip or Brotli versions of the "
           "files: faster pages and less data transferred out.")
    price = config.get("PriceClass")
    expect(price == "PriceClass_100", f"The distribution uses {price}. All the shop's customers are in North "
           "America and Europe, so use PriceClass_100: it serves them just as well, and serves anyone else from "
           "those lower-priced edge locations.")
    print(f"Edge locations cache the files with {OPTIMIZED}, compressed, in North America and Europe")

elif step == "errors":
    responses = distribution()["DistributionConfig"].get("CustomErrorResponses", {}).get("Items", [])
    by_code = {r["ErrorCode"]: r for r in responses}
    expect(403 in by_code, "Add a custom_error_response for error_code 403. Once the bucket is private, S3 "
           "answers 403 AccessDenied (not 404) for a key that doesn't exist, because CloudFront may not list the "
           "bucket.")
    page = by_code[403]
    expect(page.get("ResponsePagePath") == "/404.html", f"The 403 error response serves "
           f"{page.get('ResponsePagePath') or 'no page'}; serve /404.html.")
    expect(str(page.get("ResponseCode")) == "404", f"The 403 error response returns status "
           f"{page.get('ResponseCode') or 403}. Return 404, so browsers, search engines and caches know the page "
           "doesn't exist.")
    print("Missing pages return /404.html with status 404")

elif step == "waf":
    acl_arn = distribution()["DistributionConfig"].get("WebACLId")
    expect(acl_arn, "The distribution has no AWS WAF web ACL. Set web_acl_id to the web ACL's ARN.")
    expect(acl_arn.startswith("arn:aws:wafv2:") and ":global/webacl/" in acl_arn, f"web_acl_id is {acl_arn}; use "
           "the ARN of an AWS WAF web ACL created with scope = \"CLOUDFRONT\".")
    name, acl_id = acl_arn.split("/")[-2:]
    acl = aws("wafv2", region_name="us-east-1").get_web_acl(Name=name, Scope="CLOUDFRONT", Id=acl_id)["WebACL"]
    expect("Allow" in acl["DefaultAction"], "The web ACL's default action blocks everything. Allow by default and "
           "let the rules block the bad requests.")
    rules = acl.get("Rules", [])
    rate = [r for r in rules if "RateBasedStatement" in r["Statement"]]
    expect(rate, "The web ACL has no rate-based rule. Add one that blocks an IP address after 1,000 requests in 5 "
           "minutes.")
    limit = rate[0]["Statement"]["RateBasedStatement"]
    expect("Block" in rate[0].get("Action", {}), "The rate-based rule doesn't block. Set its action to block {}.")
    expect(limit.get("AggregateKeyType", "IP") == "IP" and limit["Limit"] <= 1000
           and limit.get("EvaluationWindowSec", 300) == 300, f"The rate-based rule allows {limit['Limit']} requests "
           f"per {limit.get('EvaluationWindowSec', 300)} seconds per {limit.get('AggregateKeyType', 'IP')}; it should "
           "block an IP address after 1,000 requests in 5 minutes.")
    managed = [r for r in rules if r["Statement"].get("ManagedRuleGroupStatement", {}).get("Name")
               == "AWSManagedRulesCommonRuleSet"]
    expect(managed, "The web ACL doesn't use the AWS managed rule group AWSManagedRulesCommonRuleSet (common web "
           "exploits).")
    expect("None" in managed[0].get("OverrideAction", {}), "The managed rule group only counts matches. Use "
           "override_action { none {} } so its rules block requests.")
    print(f"AWS WAF ({name}) rate-limits each IP address and blocks common web exploits")

else:
    fail(f"Unknown step {step}")
