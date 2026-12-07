"""Checks for the endpoint configuration lab.

Usage: check.py models|ab-test|serverless|data-capture|async|autoscaling

The first three read what Apply created through the SageMaker API. The emulator can't run
endpoints or store data capture and asynchronous settings, so the last three inspect the plan
Terraform would apply in AWS (deploy_to_aws = true).
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from cloudlearn.checks import aws, expect, fail, workspace

step = sys.argv[1]
sagemaker = aws("sagemaker")


def endpoint_config(name: str) -> dict:
    try:
        return sagemaker.describe_endpoint_config(EndpointConfigName=name)
    except sagemaker.exceptions.ClientError:
        fail(f"Endpoint configuration {name} not found. Did you run Apply?")


def aws_plan() -> list[dict]:
    """Planned resources with deploy_to_aws = true."""
    with tempfile.TemporaryDirectory() as tmp:
        plan_file = str(Path(tmp) / "aws.plan")
        run = subprocess.run(["terraform", "plan", "-var", "deploy_to_aws=true", "-out", plan_file,
                              "-input=false", "-lock=false", "-no-color"],
                             cwd=workspace(), capture_output=True, text=True, timeout=300)
        if run.returncode != 0:
            fail(f"`terraform plan -var deploy_to_aws=true` failed:\n{(run.stderr or run.stdout)[-1500:]}")
        shown = subprocess.run(["terraform", "show", "-json", plan_file], cwd=workspace(),
                               capture_output=True, text=True, timeout=120)
    resources = json.loads(shown.stdout)["planned_values"]["root_module"].get("resources", [])
    return resources


def planned(resources: list[dict], address: str) -> dict:
    for resource in resources:
        if resource["address"] == address:
            return resource.get("values", {})
    fail(f"{address} is not in the plan for AWS")


def check_models():
    for version in ("v1", "v2"):
        try:
            model = sagemaker.describe_model(ModelName=f"churn-xgb-{version}")
        except sagemaker.exceptions.ClientError:
            fail(f"Model churn-xgb-{version} not found. Did you run Apply?")
        container = model["PrimaryContainer"]
        expect("sagemaker-xgboost" in container["Image"],
               f"churn-xgb-{version} uses image {container['Image']}; expected the built-in XGBoost image")
        expect(container.get("ModelDataUrl", "").endswith(f"/models/churn/{version}/model.tar.gz"),
               f"churn-xgb-{version} loads {container.get('ModelDataUrl')}")
    role_name = model["ExecutionRoleArn"].rsplit("/", 1)[-1]
    trust = aws("iam").get_role(RoleName=role_name)["Role"]["AssumeRolePolicyDocument"]
    if isinstance(trust, str):
        trust = json.loads(trust)
    principals = json.dumps(trust)
    expect("sagemaker.amazonaws.com" in principals,
           f"The execution role {role_name} must trust sagemaker.amazonaws.com")
    print("Both model versions use the built-in XGBoost image, their own artifacts and an "
          "execution role SageMaker can assume")


def check_ab_test():
    config = endpoint_config("churn-ab-test")
    variants = {v["VariantName"]: v for v in config["ProductionVariants"]}
    expect("challenger" in variants,
           f"churn-ab-test has the variants {sorted(variants)}; add a challenger variant (TODO 1)")
    expect(variants["challenger"]["ModelName"] == "churn-xgb-v2",
           f"The challenger serves {variants['challenger']['ModelName']}; it should serve churn-xgb-v2")
    expect(variants.get("champion", {}).get("ModelName") == "churn-xgb-v1",
           "The champion variant should keep serving churn-xgb-v1")
    weights = {name: float(v.get("InitialVariantWeight", 1)) for name, v in variants.items()}
    share = weights["challenger"] / sum(weights.values())
    expect(abs(share - 0.10) < 0.005,
           f"The challenger gets {share:.0%} of the traffic (weights {weights}); weights are relative, "
           "so make it 10% (TODO 1)")
    expect(variants["champion"].get("InitialInstanceCount", 0) >= 2,
           "Keep at least two champion instances, so the endpoint survives losing one")
    print("churn-ab-test sends 90% of requests to the champion (v1) and 10% to the challenger (v2)")


def check_serverless():
    config = endpoint_config("churn-serverless")
    variant = config["ProductionVariants"][0]
    serverless = variant.get("ServerlessConfig")
    expect(serverless, "churn-serverless still uses instances; give its variant a serverless_config "
                       "block instead of an instance type and count (TODO 3)")
    expect(not variant.get("InstanceType"),
           "A serverless variant has no instance type or instance count (TODO 3)")
    expect(serverless.get("MemorySizeInMB") == 2048,
           f"Memory is {serverless.get('MemorySizeInMB')} MB; use 2048 MB (TODO 3)")
    expect(serverless.get("MaxConcurrency") == 10,
           f"Max concurrency is {serverless.get('MaxConcurrency')}; use 10 (TODO 3)")
    print("churn-serverless runs on serverless inference with 2048 MB and up to 10 concurrent requests")


def check_data_capture():
    values = planned(aws_plan(), "aws_sagemaker_endpoint_configuration.ab_test")
    captures = values.get("data_capture_config") or []
    expect(captures, "In AWS, churn-ab-test would have no data capture. Add the dynamic "
                     "data_capture_config block (TODO 2)")
    capture = captures[0]
    expect(capture.get("enable_capture") is not False, "Set enable_capture = true (TODO 2)")
    expect(capture.get("initial_sampling_percentage") == 20,
           f"Sampling is {capture.get('initial_sampling_percentage')}%; capture 20% of requests (TODO 2)")
    modes = sorted(o.get("capture_mode") for o in capture.get("capture_options", []))
    expect(modes == ["Input", "Output"],
           f"Capture modes are {modes}; capture both Input and Output, which Model Monitor compares "
           "(TODO 2)")
    expect(str(capture.get("destination_s3_uri", "")).startswith("s3://ml-model-artifacts/data-capture"),
           "Write captured data under s3://ml-model-artifacts/data-capture/ (TODO 2)")
    print("In AWS, 20% of requests and responses would be captured to S3 for monitoring")


def check_async():
    values = planned(aws_plan(), "aws_sagemaker_endpoint_configuration.async[0]")
    configs = values.get("async_inference_config") or []
    expect(configs, "churn-async has no async_inference_config block (TODO 4)")
    output = (configs[0].get("output_config") or [{}])[0]
    expect(str(output.get("s3_output_path", "")).startswith("s3://ml-model-artifacts/async-results"),
           f"Results go to {output.get('s3_output_path')!r}; use s3://ml-model-artifacts/async-results/ "
           "(TODO 4)")
    notification = (output.get("notification_config") or [{}])[0]
    topic = aws("sns").list_topics()["Topics"]
    arns = [t["TopicArn"] for t in topic if t["TopicArn"].endswith(":churn-async-results")]
    expect(arns, "The SNS topic churn-async-results doesn't exist. Did you run Apply?")
    expect(notification.get("success_topic") == arns[0] and notification.get("error_topic") == arns[0],
           "Notify the churn-async-results topic on success and on error (TODO 4)")
    client = (configs[0].get("client_config") or [{}])[0]
    expect(client.get("max_concurrent_invocations_per_instance") == 4,
           "Limit each instance to 4 concurrent invocations in client_config (TODO 4)")
    print("In AWS, churn-async would queue requests, write results to S3 and notify through SNS")


def check_autoscaling():
    resources = aws_plan()
    target = planned(resources, "aws_appautoscaling_target.champion[0]")
    expect(target.get("resource_id") == "endpoint/churn/variant/champion",
           f"The scalable target is {target.get('resource_id')!r}; scale endpoint/churn/variant/champion")
    expect(target.get("scalable_dimension") == "sagemaker:variant:DesiredInstanceCount",
           "Scale the dimension sagemaker:variant:DesiredInstanceCount")
    expect((target.get("min_capacity"), target.get("max_capacity")) == (2, 6),
           f"Capacity is {target.get('min_capacity')} to {target.get('max_capacity')}; use 2 to 6 (TODO 5)")
    policies = [r for r in resources if r["type"] == "aws_appautoscaling_policy"]
    expect(policies, "There is no scaling policy; add a target tracking policy (TODO 5)")
    policy = policies[0]["values"]
    expect(policy.get("policy_type") == "TargetTrackingScaling",
           f"The policy type is {policy.get('policy_type')!r}; use TargetTrackingScaling (TODO 5)")
    config = (policy.get("target_tracking_scaling_policy_configuration") or [{}])[0]
    metric = (config.get("predefined_metric_specification") or [{}])[0]
    expect(metric.get("predefined_metric_type") == "SageMakerVariantInvocationsPerInstance",
           "Track the predefined metric SageMakerVariantInvocationsPerInstance (TODO 5)")
    expect(config.get("target_value") == 700, f"The target is {config.get('target_value')}; use 700 (TODO 5)")
    expect((config.get("scale_in_cooldown") or 0) > (config.get("scale_out_cooldown") or 0),
           "Scale out quickly and in slowly: make scale_in_cooldown longer than scale_out_cooldown (TODO 5)")
    print("In AWS, the champion variant would scale between 2 and 6 instances to keep about 700 "
          "invocations per instance a minute")


{"models": check_models, "ab-test": check_ab_test, "serverless": check_serverless,
 "data-capture": check_data_capture, "async": check_async, "autoscaling": check_autoscaling}[step]()
