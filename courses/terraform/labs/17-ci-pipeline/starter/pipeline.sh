#!/usr/bin/env bash
# A pipeline in miniature: what a CI system runs for every pull request, and after every merge.
#   bash pipeline.sh plan    on a pull request: check the code, save a plan, run the policies
#   bash pipeline.sh apply   after the merge: apply exactly the plan that was reviewed
set -euo pipefail
export TF_IN_AUTOMATION=1 # leaves out advice meant for people at a terminal

case "${1:-}" in
  plan)
    terraform fmt -check -recursive
    terraform init -input=false
    terraform validate
    # TODO: plan without asking for input, wait up to a minute for the state lock, and save the
    #       plan in the file tfplan.
    # TODO: write the saved plan as JSON to plan.json, for the policy checks.
    bash policy.sh plan.json
    ;;
  apply)
    # TODO: apply exactly the saved plan tfplan, without asking for input.
    # Plan files can contain secrets: don't leave them lying around.
    rm -f tfplan plan.json
    ;;
  *)
    echo "usage: bash pipeline.sh plan|apply" >&2
    exit 2
    ;;
esac
