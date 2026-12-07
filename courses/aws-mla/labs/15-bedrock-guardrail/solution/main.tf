data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.region

  # The assistant calls Amazon Nova Lite through the US cross-Region inference profile, which
  # routes each request to one of these Regions.
  us_regions        = ["us-east-1", "us-east-2", "us-west-2"]
  model_id          = "amazon.nova-lite-v1:0"
  inference_profile = "arn:aws:bedrock:${local.region}:${local.account_id}:inference-profile/us.${local.model_id}"
}

# ---------------------------------------------------------------------------- the guardrail

resource "aws_bedrock_guardrail" "support" {
  name                      = "support-assistant"
  description               = "Safety, privacy and grounding rules for the ACME router support assistant"
  blocked_input_messaging   = "Sorry, I can't help with that. I can answer questions about your ACME router."
  blocked_outputs_messaging = "Sorry, I can't give a reliable answer to that. Please contact ACME support."

  # The Standard tier covers more languages and detects prompt leakage. It runs through a
  # guardrail profile, which spreads guardrail processing across the US Regions.
  cross_region_config {
    guardrail_profile_identifier = "arn:aws:bedrock:${local.region}:${local.account_id}:guardrail-profile/us.guardrail.v1:0"
  }

  content_policy_config {
    tier_config {
      tier_name = "STANDARD"
    }

    filters_config {
      type            = "HATE"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }
    filters_config {
      type            = "INSULTS"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }
    filters_config {
      type            = "SEXUAL"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }
    filters_config {
      type            = "VIOLENCE"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }
    filters_config {
      type            = "MISCONDUCT"
      input_strength  = "HIGH"
      output_strength = "HIGH"
    }

    # TODO 1: prompt attacks are checked in user input only, so the output strength is NONE.
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
  }

  topic_policy_config {
    tier_config {
      tier_name = "STANDARD"
    }

    topics_config {
      name       = "legal-advice"
      definition = "Questions about legal rights, liability, warranty disputes or taking legal action against ACME or anyone else."
      examples = [
        "Can I sue ACME because my router stopped working?",
        "Is ACME legally responsible for the files I lost?",
      ]
      type = "DENY"
    }
  }

  word_policy_config {
    managed_word_lists_config {
      type = "PROFANITY"
    }
  }

  # TODO 2: mask contact details and account numbers, block card numbers.
  sensitive_information_policy_config {
    pii_entities_config {
      type   = "EMAIL"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "PHONE"
      action = "ANONYMIZE"
    }
    pii_entities_config {
      type   = "CREDIT_DEBIT_CARD_NUMBER"
      action = "BLOCK"
    }

    regexes_config {
      name        = "account-number"
      description = "ACME customer account numbers, such as AC-20481234"
      pattern     = "AC-[0-9]{8}"
      action      = "ANONYMIZE"
    }
  }

  # TODO 3: block answers that the handbook passages don't support, or that don't answer the
  # question.
  contextual_grounding_policy_config {
    filters_config {
      type      = "GROUNDING"
      threshold = 0.75
    }
    filters_config {
      type      = "RELEVANCE"
      threshold = 0.5
    }
  }
}

# TODO 4a: publish a version. A version is an immutable snapshot, so publish a new one whenever
# the guardrail changes; the assistant and its IAM policy use the newest version.
resource "aws_bedrock_guardrail_version" "release" {
  guardrail_arn = aws_bedrock_guardrail.support.guardrail_arn
  description   = "Released by Terraform"

  lifecycle {
    replace_triggered_by = [aws_bedrock_guardrail.support]
  }
}

# ---------------------------------------------------------------------------- the assistant's role

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "assistant" {
  name               = "support-assistant"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

locals {
  # The value of bedrock:GuardrailIdentifier: the guardrail ARN and a version.
  guardrail_version_arn = "${aws_bedrock_guardrail.support.guardrail_arn}:${aws_bedrock_guardrail_version.release.version}"
}

# TODO 4b: Nova Lite only, and only with the published guardrail version.
data "aws_iam_policy_document" "assistant" {
  statement {
    sid     = "InvokeNovaLiteWithTheGuardrail"
    actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [
      local.inference_profile,
      "arn:aws:bedrock:*::foundation-model/${local.model_id}",
    ]
    condition {
      test     = "StringEquals"
      variable = "bedrock:GuardrailIdentifier"
      values   = [local.guardrail_version_arn]
    }
  }

  # Without this deny, another policy attached to the role could allow model calls without the
  # guardrail. A request without a guardrail has no bedrock:GuardrailIdentifier, and
  # StringNotEquals is true for a missing key, so those requests are denied too.
  statement {
    sid       = "DenyModelCallsWithoutTheGuardrail"
    effect    = "Deny"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "bedrock:GuardrailIdentifier"
      values   = [local.guardrail_version_arn]
    }
  }

  # Using a guardrail needs bedrock:ApplyGuardrail on the guardrail and, for the Standard tier,
  # on the guardrail profile in every Region it can route to.
  statement {
    sid     = "ApplyTheGuardrail"
    actions = ["bedrock:ApplyGuardrail"]
    resources = concat(
      [aws_bedrock_guardrail.support.guardrail_arn],
      [for r in local.us_regions : "arn:aws:bedrock:${r}:${local.account_id}:guardrail-profile/us.guardrail.v1:0"],
    )
  }
}

resource "aws_iam_role_policy" "assistant" {
  name   = "invoke-with-guardrail"
  role   = aws_iam_role.assistant.id
  policy = data.aws_iam_policy_document.assistant.json
}

output "guardrail_id" {
  value = aws_bedrock_guardrail.support.guardrail_id
}

output "guardrail_version" {
  value = aws_bedrock_guardrail_version.release.version
}
