"""Checks for the multi-region lab. Usage: check.py eu|module|sydney|outputs"""

import sys

from cloudlearn.checks import aws, expect, terraform_output, terraform_resources

REGIONS = ("us-east-1", "eu-west-1", "ap-southeast-2")


def parameter(name: str, region: str) -> dict | None:
    ssm = aws("ssm", region_name=region)
    try:
        return ssm.get_parameter(Name=name)["Parameter"]
    except ssm.exceptions.ParameterNotFound:
        return None


def regions_with(name: str) -> list[str]:
    return [region for region in REGIONS if parameter(name, region)]


step = sys.argv[1]

if step == "eu":
    name = "/multiregion/eu-only"
    found = regions_with(name)
    expect(found, f"Parameter {name} not found in any region. Add it with `provider = aws.eu` and Apply.")
    expect(found == ["eu-west-1"], f"{name} exists in {', '.join(found)}; it belongs in eu-west-1 only. "
           "Check the eu provider's region and the parameter's `provider` argument.")
    value = parameter(name, "eu-west-1")["Value"]
    expect(value == "customer data stays in the EU", f"{name} has the value {value!r}.")
    print(f"{name} exists in eu-west-1 and nowhere else")

elif step == "module":
    name = "/multiregion/greeting"
    found = regions_with(name)
    expect(sorted(found) == ["eu-west-1", "us-east-1"], f"{name} exists in {found or 'no region'}; expected "
           "us-east-1 and eu-west-1. Map aws.primary = aws and aws.replica = aws.eu in the module block.")
    for region in found:
        value = parameter(name, region)["Value"]
        expect(value == "hello", f"{name} in {region} has the value {value!r}; expected 'hello'.")
    addresses = {r["address"] for r in terraform_resources("aws_ssm_parameter")}
    expected = {"module.greeting.aws_ssm_parameter.primary", "module.greeting.aws_ssm_parameter.replica"}
    expect(expected <= addresses, f"Create the greeting through `module \"greeting\"`; the state has "
           f"{', '.join(sorted(addresses))}.")
    print(f"module.greeting writes {name} to us-east-1 and eu-west-1")

elif step == "sydney":
    name = "/multiregion/sydney"
    found = regions_with(name)
    expect(found == ["ap-southeast-2"], f"{name} exists in {found or 'no region'}; expected ap-southeast-2 only.")
    sydney = [r for r in terraform_resources("aws_ssm_parameter") if r["values"].get("name") == name]
    expect(sydney and sydney[0]["values"].get("region") == "ap-southeast-2",
           "The state does not record ap-southeast-2 for the Sydney parameter.")
    print(f"{name} exists in ap-southeast-2")

elif step == "outputs":
    regions = terraform_output("regions")
    expect(regions == {"home": "us-east-1", "eu": "eu-west-1"}, f"regions is {regions!r}; expected "
           "{'home': 'us-east-1', 'eu': 'eu-west-1'}, read from the two aws_region data sources.")
    print("regions reads us-east-1 and eu-west-1 from two provider configurations")
