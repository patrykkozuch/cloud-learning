"""Checks for the pipeline lab. Usage: check.py pipeline|ports|tags|deletions|deployed

`pipeline` reads pipeline.sh and runs its plan stage in a copy of the workspace. The policy checks
run policy.sh against saved plans in checks/fixtures, made with `terraform show -json`.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

FIXTURES = Path(os.environ["LAB_DIR"]) / "checks" / "fixtures"
PARAMETER = "/pipeline/release"


def commands(path: Path) -> list[str]:
    """The lines of a shell script that are not comments."""
    expect(path.is_file(), f"{path.name} is missing. Click Reset lab files to get it back.")
    return [line.strip() for line in path.read_text().splitlines() if line.strip() and not line.strip().startswith("#")]


def policy(fixture: str, allow_destroy: bool = False) -> tuple[int, str]:
    """Run the workspace's policy.sh against a saved plan."""
    env = {key: value for key, value in os.environ.items() if key != "ALLOW_DESTROY"}
    if allow_destroy:
        env["ALLOW_DESTROY"] = "1"
    run = subprocess.run(["bash", "policy.sh", str(FIXTURES / fixture)], cwd=workspace(), env=env,
                         capture_output=True, text=True, timeout=60)
    output = (run.stdout + run.stderr).strip()
    expect("jq: error" not in output, f"A jq filter in policy.sh doesn't work:\n{output[-800:]}")
    return run.returncode, output


def expect_blocked(fixture: str, what: str, todo: str, mention: str = "") -> None:
    code, output = policy(fixture)
    expect(code != 0, f"policy.sh lets through a plan where {what}. {todo}\nIts output:\n{output[-800:]}")
    if mention:
        expect(mention in output, f"policy.sh blocks a plan where {what}, but its output doesn't say why. Print the "
               f"address of the offending resource.\nIts output:\n{output[-800:]}")


def expect_allowed(fixture: str, what: str, allow_destroy: bool = False) -> None:
    code, output = policy(fixture, allow_destroy)
    expect(code == 0, f"policy.sh blocks a plan where {what}, which is allowed.\nIts output:\n{output[-800:]}")


step = sys.argv[1]

if step == "pipeline":
    lines = commands(workspace() / "pipeline.sh")
    plans = [line for line in lines if re.match(r"terraform\s+plan\b", line)]
    expect(plans, "pipeline.sh never runs terraform plan. Replace the first TODO in the plan stage.")
    expect(re.search(r"-out[= ]tfplan\b", plans[0]), f"`{plans[0]}` doesn't save the plan. Add -out=tfplan.")
    expect("-input=false" in plans[0], f"`{plans[0]}` could wait for input that never comes. Add -input=false.")
    expect("-lock-timeout=" in plans[0], f"`{plans[0]}` gives up at once if another job holds the state lock. Add "
           "-lock-timeout=1m.")
    expect(any(re.match(r"terraform\s+show\s+-json\s+tfplan\s*>\s*plan\.json", line) for line in lines),
           "pipeline.sh doesn't write the saved plan as JSON. Add `terraform show -json tfplan > plan.json`.")
    applies = [line for line in lines if re.match(r"terraform\s+apply\b", line)]
    expect(applies, "pipeline.sh never runs terraform apply. Replace the TODO in the apply stage.")
    expect(re.search(r"\stfplan(\s|;|&|$)", applies[0]), f"`{applies[0]}` makes a new plan, which nobody reviewed. "
           "Apply the saved plan: put tfplan at the end of the command.")
    expect("-input=false" in applies[0], f"`{applies[0]}` could wait for input. Add -input=false.")
    # Run the plan stage in a copy, so that the workspace's own files and state stay untouched.
    root = workspace()
    expect((root / ".terraform").is_dir(), "Click **Init** first.")
    with tempfile.TemporaryDirectory() as tmp:
        for path in root.iterdir():
            if path.is_file() and path.name not in ("tfplan", "plan.json"):
                shutil.copy(path, tmp)
        env = {**os.environ, "TF_DATA_DIR": str(root / ".terraform")}
        env.pop("ALLOW_DESTROY", None)
        run = subprocess.run(["bash", "pipeline.sh", "plan"], cwd=tmp, env=env, capture_output=True, text=True,
                             timeout=300)
        output = (run.stdout + run.stderr).strip()
        expect(run.returncode == 0, f"`bash pipeline.sh plan` fails:\n{output[-1500:]}")
        expect((Path(tmp) / "tfplan").is_file(), "The plan stage finished, but left no tfplan file.")
        try:
            planned = json.loads((Path(tmp) / "plan.json").read_text())
        except (OSError, json.JSONDecodeError):
            fail("The plan stage finished, but plan.json is missing or isn't JSON.")
        expect("format_version" in planned, "plan.json doesn't look like `terraform show -json tfplan` output.")
    print("The plan stage checks the code, saves the plan, converts it to JSON and runs the policies; the apply "
          "stage applies the saved plan")

elif step == "ports":
    expect_blocked("open-ssh.json", "port 22 is open to 0.0.0.0/0", "Add rule 2.", mention="22")
    expect_allowed("good.json", "only ports 80 and 443 are open to 0.0.0.0/0")
    expect_allowed("internal-ssh.json", "port 22 is open only to 10.0.0.0/8, not to the internet")
    print("policy.sh blocks ports other than 80 and 443 open to the internet, and nothing else")

elif step == "tags":
    expect_blocked("untagged.json", "no resource has an owner tag", "Add rule 3.", mention="aws_vpc_security_group")
    code, output = policy("untagged.json")
    expect("aws_ssm_parameter.release" in output, "policy.sh misses aws_ssm_parameter.release, which has no owner "
           "tag either: its tags_all is not known at plan time, so it is in .change.after_unknown instead of "
           f".change.after. Count an unknown owner as a violation.\nIts output:\n{output[-800:]}")
    expect_allowed("good.json", "every resource has an owner tag")
    print("policy.sh blocks resources without an owner tag")

elif step == "deletions":
    expect_blocked("replace.json", "the security group is replaced", "Rule 1 should catch this: did a change break it?")
    expect_allowed("replace.json", "the security group is replaced with ALLOW_DESTROY=1", allow_destroy=True)
    print("policy.sh blocks deletions and replacements unless someone approves them with ALLOW_DESTROY=1")

elif step == "deployed":
    groups = aws("ec2").describe_security_groups(Filters=[{"Name": "group-name", "Values": ["pipeline-web"]}])
    expect(groups["SecurityGroups"], "Security group pipeline-web not found. Run the pipeline's apply stage.")
    group = groups["SecurityGroups"][0]
    open_ports = sorted({p.get("FromPort") for p in group.get("IpPermissions", [])
                         if any(r.get("CidrIp") == "0.0.0.0/0" for r in p.get("IpRanges", []))})
    expect(open_ports == [80, 443], f"pipeline-web opens {open_ports} to the internet; expected [80, 443].")
    expect(any(t["Key"] == "owner" for t in group.get("Tags", [])), "pipeline-web has no owner tag. Add default_tags "
           "to the provider block, then run both stages of the pipeline.")
    ssm = aws("ssm")
    try:
        value = ssm.get_parameter(Name=PARAMETER)["Parameter"]["Value"]
    except ssm.exceptions.ParameterNotFound:
        fail(f"Parameter {PARAMETER} not found. Run the pipeline's apply stage.")
    tags = ssm.list_tags_for_resource(ResourceType="Parameter", ResourceId=PARAMETER).get("TagList", [])
    expect(any(t["Key"] == "owner" for t in tags), f"{PARAMETER} has no owner tag.")
    history = [h["Value"] for h in ssm.get_parameter_history(Name=PARAMETER).get("Parameters", [])]
    expect("1.0.1" in history, f"{PARAMETER} was never 1.0.1 (its history: {', '.join(history)}). Do step 6: "
           "the colleague's change makes your saved plan stale.")
    expect(value == "1.1.0", f"{PARAMETER} is {value!r}. Plan release 1.1.0 again after the stale plan was "
           "refused, and apply it.")
    print("Release 1.1.0 is deployed through the pipeline, after a stale plan was refused and planned again")
