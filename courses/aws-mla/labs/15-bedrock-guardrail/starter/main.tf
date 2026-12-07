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

    # TODO 1: add the prompt attack filter. It screens user input only, so its output
    # strength must be NONE.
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

  # TODO 2: add a sensitive_information_policy_config block that masks email addresses,
  # phone numbers and ACME account numbers (AC- followed by eight digits) and blocks card
  # numbers. Built-in types go in pii_entities_config blocks, your own patterns in
  # regexes_config blocks.

  # TODO 3: add a contextual_grounding_policy_config block that blocks answers with a
  # grounding score below 0.75 or a relevance score below 0.5.
}

# TODO 4a: publish a version of the guardrail with an aws_bedrock_guardrail_version resource.
# A version is an immutable snapshot, so make Terraform publish a new one whenever the
# guardrail changes (lifecycle replace_triggered_by).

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

# TODO 4b: this policy lets the assistant call any model, with or without a guardrail. Allow
# only Nova Lite (the inference profile and the foundation model in each US Region), and only
# when the condition key bedrock:GuardrailIdentifier is "<guardrail ARN>:<published version>".
# Deny model calls with any other value, so that no other policy can open a way around the
# guardrail. Allow bedrock:ApplyGuardrail on the guardrail and on its guardrail profile in each
# US Region.
data "aws_iam_policy_document" "assistant" {
  statement {
    sid       = "InvokeAnyModel"
    actions   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream", "bedrock:ApplyGuardrail"]
    resources = ["*"]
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
