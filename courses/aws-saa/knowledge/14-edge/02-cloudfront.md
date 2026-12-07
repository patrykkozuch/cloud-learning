---
title: Content delivery with CloudFront
minutes: 35
objectives:
  - Explain how CloudFront serves cached and dynamic content from edge locations
  - Keep origins private with origin access control, VPC origins and origin-facing restrictions
  - Tune caching with cache behaviors, cache and origin request policies, TTLs and versioned file names
  - Restrict content with HTTPS, signed URLs or cookies and geographic restrictions, and run code at the edge
  - Control CloudFront costs with price classes, caching and flat-rate plans
key_points:
  - Edge locations answer from their cache; regional edge caches and Origin Shield reduce what reaches the origin
  - Origin access control (OAC) lets only your distribution read a private S3 bucket; VPC origins keep load balancers and instances in private subnets
  - Cache behaviors send path patterns to different origins, each with a cache policy that defines the cache key and TTLs
  - Signed URLs protect individual files; signed cookies protect many files without changing their URLs
  - A certificate for a custom domain on CloudFront must be in ACM in us-east-1
  - CloudFront Functions run lightweight JavaScript on every request; Lambda@Edge runs longer Node.js or Python code with network access
pretest: [cf-static-global, cf-custom-domain-cert]
labs: [cloudfront-edge]
---

## How CloudFront works

Amazon CloudFront is AWS's content delivery network (CDN). A **distribution** has a domain name
such as `d111111abcdef8.cloudfront.net` (or your own domain), one or more **origins** — where the
content really lives — and **cache behaviors** that decide how each request is handled.

```mermaid
flowchart LR
  v((Viewer)) -->|nearest edge location| e[Edge location<br/>cache]
  e -->|miss| r[Regional edge cache]
  r -->|miss| os[Origin Shield<br/>optional]
  os --> o[(Origin:<br/>S3, ALB, EC2, any HTTP server)]
```

1. DNS sends the viewer to a nearby **edge location**, which terminates the TLS connection.
2. If the object is in the edge cache and still fresh, the edge location answers at once (a
   **cache hit**).
3. Otherwise it asks a **regional edge cache**, a larger cache shared by many edge locations, and
   then the origin. Responses travel over the AWS global network.
4. **Origin Shield** is an optional extra caching layer in one Region of your choice. All
   regional caches go through it, so the origin receives fewer requests — useful when many
   edge locations would otherwise ask for the same object.

CloudFront speeds up **dynamic** content too: TLS ends close to the user, and connections to the
origin are kept open and reused over the AWS network. It supports all HTTP methods, WebSockets,
gRPC and HTTP/3. It does not carry other protocols — for UDP or arbitrary TCP, see *Global
Accelerator* in the next lesson.

```question
id: cf-api-and-images
prompt: >-
  A company's application serves product images from an S3 bucket and its API from an
  Application Load Balancer. Users worldwide complain that images load slowly. The API must
  never return cached data. Which solution meets these requirements with the LEAST operational
  overhead?
choices:
  - text: One CloudFront distribution with the S3 bucket as the default origin with a caching policy, and a /api/* cache behavior for the load balancer with caching disabled
    correct: true
  - text: Two distributions, one per origin, each with its own domain name
    why: Works, but adds a second domain, certificate and set of CORS rules to manage.
  - text: S3 Cross-Region Replication of the images to buckets in every continent, with Route 53 latency routing
    why: Many buckets to manage, and still far from most users compared with hundreds of edge locations.
  - text: An ElastiCache cluster in front of the API and the bucket
    why: ElastiCache caches data inside one Region; it does not bring content closer to users.
explanation: >-
  Cache behaviors match path patterns and send each to its own origin with its own cache policy;
  the managed CachingDisabled policy suits APIs.
```

## Origins, and keeping them private

| Origin | How to make CloudFront the only way in |
|---|---|
| S3 bucket (REST endpoint) | **Origin access control (OAC)**: CloudFront signs requests with SigV4, and the bucket policy allows `cloudfront.amazonaws.com` only when `AWS:SourceArn` is your distribution. Block Public Access stays on. |
| S3 static website endpoint | It's an ordinary public HTTP server to CloudFront, so OAC can't sign requests to it. Prefer the REST endpoint, and handle redirects at the edge. |
| ALB, NLB or EC2 instance | **VPC origins** (since November 2024, at no extra charge): the origin stays in a **private subnet**, reachable only from your distributions — also across accounts since November 2025. |
| A public ALB or custom HTTP server | Allow only the managed prefix list `com.amazonaws.global.cloudfront.origin-facing` in the security group, and have CloudFront add a **secret custom header** that the ALB (or AWS WAF) checks, so that other distributions can't use it. |
| Lambda function URL | OAC signs requests to the function URL. |

OAC replaces the older **origin access identity (OAI)**: OAC supports objects encrypted with
SSE-KMS (the KMS key policy must allow CloudFront to decrypt), all Regions, and requests that
write, such as `PUT`.

An **origin group** pairs a primary and a secondary origin. When the primary returns a chosen
error status (such as 500, 502, 503 or 504) or doesn't respond, CloudFront retries the request on
the secondary — for example an S3 bucket in another Region kept in sync with replication. Origin
failover applies to `GET`, `HEAD` and `OPTIONS` requests.

```card
id: c-cf-oac-vs-oai
front: OAC or OAI for an S3 origin?
back: Origin access control (OAC). It signs every request with SigV4, supports SSE-KMS, all Regions and write requests, and also works for Lambda function URLs. Origin access identity (OAI) is legacy. Either way, the bucket stays private and its policy allows only CloudFront.
```

## Caching

A **cache behavior** matches a **path pattern** (such as `/api/*` or `*.jpg`), in order of
precedence, with a **default behavior** (`*`) last. Each behavior names an origin, the allowed
HTTP methods, the viewer protocol policy and three policies:

- A **cache policy** defines the **cache key** — which headers, cookies and query strings make a
  response different — and the minimum, default and maximum **TTLs**. The origin's
  `Cache-Control` and `Expires` headers set the TTL within those limits. Managed policies cover
  most needs: **CachingOptimized** for static files, **CachingDisabled** for APIs.
- An **origin request policy** forwards extra values to the origin without putting them in the
  cache key — for example the viewer's `User-Agent` for logging.
- A **response headers policy** adds headers such as CORS or `Strict-Transport-Security`.

The fewer values in the cache key, the higher the **cache hit ratio**: forwarding every cookie
and query string makes almost every request unique and sends it to the origin.

To publish new content, either wait for TTLs to expire, **invalidate** paths (the first 1,000
paths each month are free, and `/images/*` counts as one path), or — best for deployments — use
**versioned file names** such as `app.3f9c2.js`, which need no invalidation and let browsers cache
forever.

:::exam
*"Reduce the load on the origin and improve the cache hit ratio"* → remove unneeded headers,
cookies and query strings from the cache key, raise TTLs, and add **Origin Shield**. *"Users see
old files after a deployment"* → versioned file names or an invalidation. CloudFront data
transfer from AWS origins to the edge is free.
:::

## Securing content at the edge

- **HTTPS**: the viewer protocol policy can allow HTTP and HTTPS, **redirect HTTP to HTTPS**, or
  require HTTPS. A custom domain needs a certificate in **ACM in us-east-1** (whatever Region the
  origin is in) and an alias record in Route 53. The origin protocol policy separately decides
  whether CloudFront uses HTTPS to the origin.
- **Signed URLs and signed cookies** limit access to paying or signed-in users. Your application
  signs them with a private key whose public key is in a **trusted key group** of the
  distribution. A policy can limit the time window and the viewer's IP range.
- **Geographic restrictions** allow or block whole countries, answering 403 to everyone else.
  For finer rules, such as blocking some countries only on some paths, use AWS WAF.
- **Field-level encryption** encrypts chosen form fields, such as a card number, at the edge
  with your public key, so that only the backend service that holds the private key can read
  them.
- **AWS WAF** web ACLs filter requests at the edge, and **AWS Shield Standard** protects every
  distribution against common DDoS attacks at no extra charge (see the next lesson).
- **Mutual TLS**: since late 2025 CloudFront can require client certificates from viewers, and
  since January 2026 present one to origins.

```card
id: c-cf-signed-url-vs-cookie
front: CloudFront signed URLs, signed cookies or S3 presigned URLs?
back: Signed URL — one file, or clients that don't support cookies. Signed cookies — many files (a premium area, video segments) without changing their URLs. Both go through CloudFront and its cache. An S3 presigned URL goes straight to S3 with the signer's IAM permissions — for direct uploads and downloads without a CDN.
```

## Code at the edge

| | CloudFront Functions | Lambda@Edge |
|---|---|---|
| Language | JavaScript | Node.js or Python |
| Events | Viewer request and viewer response | Viewer and origin, requests and responses |
| Duration | Under a millisecond | Up to 30 seconds |
| Scale | Millions of requests per second | Up to 10,000 requests per second per Region |
| Network and request body access | No (apart from one call to an origin of the distribution) | Yes |
| Data | CloudFront KeyValueStore | Any AWS service through the SDK |
| Typical use | Redirects and URL rewrites, header changes, cache key normalization, validating a JWT | Calling other services, generating responses, image processing, authenticating against a database |

Use CloudFront Functions whenever they can do the job: they are cheaper and faster.

## Cost

- **Price classes** limit which edge locations serve your content. **Price class 100** uses
  only North America, Europe, Israel and Türkiye; **price class 200** adds the Middle East,
  India and much of Asia and Africa; **All** adds South America, Australia and New Zealand. Viewers outside
  the chosen class are still served, from a more distant edge location.
- Caching reduces origin load: fewer instances, fewer S3 requests, and data transfer from AWS
  origins to CloudFront is free.
- The **always-free tier** includes 1 TB of data transfer out and 10 million requests a month.
- **Flat-rate pricing plans** (since November 2025) bundle a distribution with AWS WAF, DDoS
  protection, Route 53 DNS, CloudWatch Logs ingestion and S3 storage credits for a fixed monthly
  price — Free, Pro ($15), Business ($200) or Premium (from $1,000) — with no overage charges.
  Each plan covers one distribution, and some features, such as legacy cache settings and
  field-level encryption, aren't supported.

```question
id: cf-video-premium
domain: secure
prompt: >-
  A video platform stores each film as thousands of small segment files in a private S3 bucket
  behind CloudFront. Only subscribers may watch, and the player requests segment URLs from a
  playlist that the team doesn't want to rewrite. How should access be controlled?
choices:
  - text: CloudFront signed cookies issued when a subscriber signs in
    correct: true
  - text: A CloudFront signed URL for every segment
    why: Would mean rewriting every URL in every playlist.
  - text: S3 presigned URLs for every segment
    why: Bypasses CloudFront's cache and still rewrites every URL.
  - text: A geographic restriction that allows only countries with subscribers
    why: Anyone in those countries could watch.
explanation: >-
  One signed cookie grants access to many files, so the URLs stay unchanged and the segments are
  still cached at the edge.
```

```reflect
prompt: An e-commerce site behind CloudFront sees a cache hit ratio of 15%. Its cache policy includes all cookies, all query strings and the User-Agent header. What would you check and change?
answer: >-
  Each distinct combination of cookies, query strings and User-Agent creates its own cache entry,
  so almost every request is a miss. Split the traffic: static assets (images, CSS, JavaScript)
  get a behavior with CachingOptimized — no cookies or query strings in the key, long TTLs and
  versioned file names. Dynamic pages and the API get their own behavior, with only the values
  the application really varies on (for example a currency cookie), or caching disabled. Values
  the origin needs but that don't change the response go in an origin request policy instead.
  Origin Shield can raise the hit ratio further for a global audience.
```
