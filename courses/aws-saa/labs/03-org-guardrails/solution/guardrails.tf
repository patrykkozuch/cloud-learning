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
      "cloudtrail:DeleteTrail",
      "guardduty:DeleteDetector",
      "config:StopConfigurationRecorder",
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

resource "aws_organizations_policy_attachment" "protect_security" {
  policy_id = aws_organizations_policy.protect_security.id
  target_id = local.root_id
}

# Guardrail 3: workloads run only in the two EU Regions. Global services stay usable.
data "aws_iam_policy_document" "eu_only" {
  statement {
    sid    = "DenyOutsideEU"
    effect = "Deny"
    not_actions = [
      "iam:*",
      "organizations:*",
      "sts:*",
      "route53:*",
      "cloudfront:*",
      "support:*",
      "budgets:*",
    ]
    resources = ["*"]

    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = ["eu-central-1", "eu-west-1"]
    }
  }
}

resource "aws_organizations_policy" "eu_only" {
  name        = "workloads-eu-only"
  description = "Workloads stay in eu-central-1 and eu-west-1."
  type        = "SERVICE_CONTROL_POLICY"
  content     = data.aws_iam_policy_document.eu_only.json

  # Policies can only be created once the organization exists.
  depends_on = [aws_organizations_organization.this]
}

resource "aws_organizations_policy_attachment" "eu_only" {
  policy_id = aws_organizations_policy.eu_only.id
  target_id = aws_organizations_organizational_unit.workloads.id
}

# Guardrail 4: sandboxes may only launch small, burstable instances.
data "aws_iam_policy_document" "sandbox_small" {
  statement {
    sid       = "OnlySmallInstances"
    effect    = "Deny"
    actions   = ["ec2:RunInstances"]
    resources = ["arn:aws:ec2:*:*:instance/*"]

    condition {
      test     = "StringNotLike"
      variable = "ec2:InstanceType"
      values   = ["t3.*", "t4g.*"]
    }
  }
}

resource "aws_organizations_policy" "sandbox_small" {
  name        = "sandbox-small-instances"
  description = "Keep sandbox costs down."
  type        = "SERVICE_CONTROL_POLICY"
  content     = data.aws_iam_policy_document.sandbox_small.json

  # Policies can only be created once the organization exists.
  depends_on = [aws_organizations_organization.this]
}

resource "aws_organizations_policy_attachment" "sandbox_small" {
  policy_id = aws_organizations_policy.sandbox_small.id
  target_id = aws_organizations_organizational_unit.sandbox.id
}
