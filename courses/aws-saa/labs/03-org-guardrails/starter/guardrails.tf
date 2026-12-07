# Guardrail 1 (done for you): no account may leave the organization.
data "aws_iam_policy_document" "deny_leave" {
  statement {
    sid       = "DenyLeaveOrganization"
    effect    = "Deny"
    actions   = ["organizations:LeaveOrganization"]
    resources = ["*"]
  }
}

resource "aws_organizations_policy" "deny_leave" {
  name        = "deny-leave-organization"
  description = "Accounts stay inside the organization's guardrails."
  type        = "SERVICE_CONTROL_POLICY"
  content     = data.aws_iam_policy_document.deny_leave.json

  # Policies can only be created once the organization exists.
  depends_on = [aws_organizations_organization.this]
}

resource "aws_organizations_policy_attachment" "deny_leave" {
  policy_id = aws_organizations_policy.deny_leave.id
  target_id = local.root_id
}

# Guardrail 2: nobody may switch off the security tooling, in any account.
data "aws_iam_policy_document" "protect_security" {
  statement {
    sid    = "ProtectSecurityTooling"
    effect = "Deny"
    actions = [
      "cloudtrail:StopLogging",
      # TODO: deleting trails, deleting GuardDuty detectors, stopping the AWS Config recorder
    ]
    resources = ["*"]
  }
}

resource "aws_organizations_policy" "protect_security" {
  name        = "protect-security-tooling"
  description = "Keep CloudTrail, GuardDuty and AWS Config running."
  type        = "SERVICE_CONTROL_POLICY"
  content     = data.aws_iam_policy_document.protect_security.json

  # Policies can only be created once the organization exists.
  depends_on = [aws_organizations_organization.this]
}

# TODO: attach protect-security-tooling where it covers every account.

# Guardrail 3: workloads run only in eu-central-1 and eu-west-1.
# TODO: a policy document that denies everything except global services
#       (iam, organizations, sts, route53, cloudfront, support, budgets)
#       when aws:RequestedRegion is not one of the two Regions,
#       a policy named "workloads-eu-only", and an attachment.

# Guardrail 4: sandboxes may only launch t3.* and t4g.* instances.
# TODO: a policy named "sandbox-small-instances" that denies ec2:RunInstances
#       on instances whose ec2:InstanceType is not t3.* or t4g.*, and an attachment.
