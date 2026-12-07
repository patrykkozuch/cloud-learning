#!/usr/bin/env bash
# Policy checks for a plan in JSON (terraform show -json tfplan). Usage: bash policy.sh plan.json
# Prints each violation, and exits with 1 if there is any, so the pipeline stops before apply.
set -euo pipefail
plan="$1"
violations=0

deny() {
  echo "POLICY VIOLATION: $*"
  violations=$((violations + 1))
}

# Runs a jq filter over the plan: every line it prints is a violation. If the filter itself is
# broken, set -e stops the script, so a typo can't wave every plan through.
check() {
  local found
  found=$(jq -r "$1" "$plan")
  while IFS= read -r line; do
    if [ -n "$line" ]; then deny "$line"; fi
  done <<< "$found"
}

# Rule 1: nothing is deleted or replaced, unless someone approved it with ALLOW_DESTROY=1.
if [ "${ALLOW_DESTROY:-0}" != 1 ]; then
  check '.resource_changes[]
    | select(.change.actions | index("delete"))
    | "\(.address) would be deleted or replaced"'
fi

# Rule 2: only ports 80 and 443 may be open to the whole internet.
check '.resource_changes[]
  | select(.type == "aws_vpc_security_group_ingress_rule")
  | select(.change.actions | index("create") or index("update"))
  | .change.after as $rule
  | select($rule.cidr_ipv4 == "0.0.0.0/0")
  | select(($rule.from_port == $rule.to_port and ($rule.from_port == 80 or $rule.from_port == 443)) | not)
  | "\(.address) opens port \($rule.from_port) to the internet"'

# Rule 3: everything that is created or updated, and can have tags, has an owner tag. Resources
# that can have tags have tags_all, which Terraform may not know yet at plan time (after_unknown):
# then the owner can't be confirmed either, and that counts as a violation too.
check '.resource_changes[]
  | select(.change.actions | index("create") or index("update"))
  | select(.change.after.tags_all != null or .change.after_unknown.tags_all != null)
  | select(.change.after.tags_all.owner == null)
  | "\(.address) has no owner tag"'

if [ "$violations" -gt 0 ]; then
  echo "$violations policy violation(s): the pipeline stops here."
  exit 1
fi
echo "All policy checks passed."
