# Reach AWS services from a private-only VPC

A payment application runs in a VPC that, by policy, has **no internet access**: no internet
gateway, no NAT gateway, no `0.0.0.0/0` route. It still needs three AWS services:

- **Amazon S3** — it downloads build artifacts from and writes reports to `saa-app-artifacts`.
- **AWS Secrets Manager** — it reads its database password at startup.
- **AWS Systems Manager Session Manager** — operators connect to instances with it instead of SSH.

`network.tf` has the VPC (`10.40.0.0/16`) with an app subnet and a route table in each of two
AZs. `storage.tf` has the bucket. Write everything else in `endpoints.tf`:

| # | Requirement |
|---|---|
| 1 | The VPC keeps no path to the internet |
| 2 | Instances in **both** AZs reach S3 privately, **at no hourly cost** |
| 3 | Through that path, the app can list `saa-app-artifacts` and get and put its objects — and **cannot** use any other bucket, so a compromised instance cannot copy data out |
| 4 | Objects in `saa-app-artifacts` can be read, written and deleted **only** through that path. Administrators must still be able to manage the bucket's settings from outside the VPC |
| 5 | Secrets Manager and the services Session Manager needs (`ssm`, `ssmmessages`, `ec2messages`) are reachable privately from **both** AZs, using their normal hostnames |
| 6 | Those endpoints accept nothing but HTTPS from inside the VPC, through a security group named `saa-endpoints` |

There is no step-by-step guide: use the lesson on NAT gateways and VPC endpoints, the hints and
the checks. **Init**, **Apply** and **Run checks** as often as you like.

:::note About the emulator
The emulator creates the endpoints and stores their policies, but it does not route traffic
through them, and it does not enforce bucket policies. The checks evaluate your policies the way
AWS would, for requests from inside and outside the endpoint.
:::

**Explore:**

- `aws ec2 describe-vpc-endpoints --query 'VpcEndpoints[].[ServiceName,VpcEndpointType,DnsEntries[0].DnsName]'`
  lists the endpoint-specific DNS names. Which application would need them instead of private DNS?
- Requirement 4 could also be met with `aws:SourceVpc`. When is that better or worse than
  `aws:SourceVpce`?
- Count the hourly charges of this design on AWS: how many interface endpoint network interfaces
  are there, and what would a third AZ add?
