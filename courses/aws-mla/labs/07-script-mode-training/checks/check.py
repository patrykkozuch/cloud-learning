"""Checks for the script-mode training lab.

Usage: check.py contract|metrics|early-stopping|checkpoints|job

The checks run train.py the way a SageMaker AI framework container does: the channels and the
model directory are given through SM_* environment variables, hyperparameters as --name value.
"""

import importlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from cloudlearn.checks import expect, fail, workspace

step = sys.argv[1]
LINE = re.compile(r"epoch=(\d+)\b.*?validation:loss=([0-9.]+).*?validation:auc=([0-9.]+)")


class Container:
    """A temporary /opt/ml-like layout with copies of the workspace's channels."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="opt-ml-"))
        for channel in ("train", "validation"):
            source = workspace() / "data" / channel
            expect(source.is_dir(), f"data/{channel} is missing from the workspace")
            shutil.copytree(source, self.root / "input" / "data" / channel)
        self.model = self.root / "model"
        self.checkpoints = self.root / "checkpoints"
        self.cwd = self.root / "code"
        self.cwd.mkdir()
        shutil.copy(workspace() / "train.py", self.cwd / "train.py")

    def run(self, *hyperparameters: str) -> str:
        env = dict(os.environ,
                   SM_CHANNEL_TRAIN=str(self.root / "input" / "data" / "train"),
                   SM_CHANNEL_VALIDATION=str(self.root / "input" / "data" / "validation"),
                   SM_MODEL_DIR=str(self.model))
        command = [sys.executable, "train.py", *hyperparameters,
                   "--checkpoint-dir", str(self.checkpoints)]
        try:
            result = subprocess.run(command, cwd=self.cwd, env=env, capture_output=True,
                                    text=True, timeout=120)
        except subprocess.TimeoutExpired:
            fail("train.py ran for more than 2 minutes")
        if result.returncode != 0:
            tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-8:])
            hint = ""
            if "No CSV files" in tail or "No such file" in tail or "FileNotFound" in tail:
                hint = ("\nThe container has no data/ folder: read the channel directories from "
                        "SM_CHANNEL_TRAIN and SM_CHANNEL_VALIDATION (TODO 1).")
            fail(f"`python train.py {' '.join(hyperparameters)}` failed in the container layout:\n"
                 f"{tail}{hint}")
        return result.stdout

    def epochs(self, output: str) -> list[tuple[int, float, float]]:
        return [(int(m.group(1)), float(m.group(2)), float(m.group(3)))
                for m in map(LINE.search, output.splitlines()) if m]

    def saved_model(self) -> dict:
        path = self.model / "model.json"
        expect(path.is_file(),
               "No model.json in SM_MODEL_DIR. SageMaker only uploads what the script writes to "
               "SM_MODEL_DIR (TODO 1)")
        return json.loads(path.read_text())

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


def validation_auc(model: dict) -> float:
    sys.path.insert(0, str(workspace()))
    train = importlib.import_module("train")
    features, labels = train.load_channel(str(workspace() / "data" / "validation"))
    scores = [train.predict(model["weights"], model["bias"], x) for x in features]
    return train.roc_auc(labels, scores)


def check_contract():
    box = Container()
    try:
        box.run("--epochs", "3", "--learning-rate", "0.05")
        model = box.saved_model()
        expect(isinstance(model, dict) and len(model.get("weights", [])) == 6,
               "model.json should hold the weights of the 6 features")
    finally:
        box.cleanup()
    print("train.py reads its channels from SM_CHANNEL_*, takes hyperparameters as arguments and "
          "writes the model to SM_MODEL_DIR")


def check_metrics():
    box = Container()
    try:
        output = box.run("--epochs", "3")
    finally:
        box.cleanup()
    lines = box.epochs(output)
    sample = next((line for line in output.splitlines() if line.strip()), "")
    expect(len(lines) == 3,
           f"Expected 3 lines like 'epoch=0 train:loss=0.5546 validation:loss=0.5472 "
           f"validation:auc=0.8243' for 3 epochs; found {len(lines)}. The script printed: "
           f"{sample!r} (TODO 2)")
    expect([n for n, _, _ in lines] == [0, 1, 2], "Number the epochs 0, 1, 2, ... (TODO 2)")
    expect(all(0.5 <= auc <= 1 for _, _, auc in lines), "validation:auc values look wrong")
    print("Each epoch prints validation:loss and validation:auc in a format metric definitions can parse")


def check_early_stopping():
    box = Container()
    try:
        output = box.run("--epochs", "300", "--patience", "3")
        model = box.saved_model()
    finally:
        box.cleanup()
    lines = box.epochs(output)
    expect(lines, "No epoch lines found; finish TODO 2 first")
    expect(len(lines) < 300,
           f"Training ran all {len(lines)} epochs. Stop once the validation loss hasn't improved "
           "for `patience` epochs (TODO 3)")
    best_epoch = model.get("epoch")
    losses = {n: loss for n, loss, _ in lines}
    expect(best_epoch in losses, f"model.json says epoch {best_epoch!r}, which never ran")
    expect(losses[best_epoch] <= min(losses.values()) + 0.001,
           f"The saved model is from epoch {best_epoch} (validation loss {losses[best_epoch]}), but "
           f"epoch {min(losses, key=losses.get)} had a lower loss. Save the best weights (TODO 3)")
    expect(lines[-1][0] - best_epoch >= 3,
           f"Training stopped at epoch {lines[-1][0]}, less than 3 epochs (the patience) after the "
           f"best epoch {best_epoch} (TODO 3)")
    auc = validation_auc(model)
    expect(auc >= 0.8, f"The saved model's validation AUC is {auc:.3f}; expected at least 0.80")
    print(f"Training stopped early at epoch {lines[-1][0]} and kept the best epoch, {best_epoch} "
          f"(validation AUC {auc:.3f})")


def check_checkpoints():
    box = Container()
    try:
        first = box.epochs(box.run("--epochs", "4", "--patience", "20"))
        expect([n for n, _, _ in first] == [0, 1, 2, 3],
               "The first run (4 epochs) should print epochs 0 to 3; finish TODO 2 first")
        files = list(box.checkpoints.glob("*")) if box.checkpoints.exists() else []
        expect(files, "Nothing was written to the checkpoint directory. Save a checkpoint after "
                      "every epoch (TODO 4)")
        # SageMaker restarts the job after a Spot interruption with the synced checkpoints.
        second = box.epochs(box.run("--epochs", "7", "--patience", "20"))
    finally:
        box.cleanup()
    epochs = [n for n, _, _ in second]
    expect(epochs == [4, 5, 6],
           f"After a restart with 4 epochs done, the script ran epochs {epochs}; it should resume "
           "at epoch 4 from the checkpoint and run 4, 5 and 6 (TODO 4)")
    print("train.py saves a checkpoint every epoch and resumes from it after an interruption")


def check_job():
    path = workspace() / "training_job.json"
    expect(path.is_file(), "training_job.json is missing")
    try:
        request = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        fail(f"training_job.json is not valid JSON: {error}")

    import botocore.session
    from botocore.validate import ParamValidator

    shape = botocore.session.get_session().get_service_model("sagemaker") \
        .operation_model("CreateTrainingJob").input_shape
    report = ParamValidator().validate(request, shape)
    if report.has_errors():
        text = report.generate_report()
        hint = " Hyperparameter values must be strings (TODO 5a)." if "HyperParameters" in text else ""
        fail(f"The CreateTrainingJob request is invalid:\n{text}\n{hint}".rstrip())

    channels = [c["ChannelName"] for c in request.get("InputDataConfig", [])]
    expect(sorted(channels) == ["train", "validation"],
           f"Channels are {channels}. The script reads SM_CHANNEL_TRAIN and SM_CHANNEL_VALIDATION, "
           "so the job needs channels named train and validation (TODO 5b)")

    sys.path.insert(0, str(workspace()))
    try:
        train = importlib.import_module("train")
    except Exception:  # noqa: BLE001
        fail(f"train.py could not be imported:\n{traceback.format_exc(limit=2)}")
    argv = []
    for name, value in request.get("HyperParameters", {}).items():
        if not name.startswith("sagemaker_"):
            argv += [f"--{name}", value]
    try:
        train.parse_args(argv)
    except SystemExit:
        fail(f"train.py rejects the hyperparameters {argv}: the names must match its arguments")

    sample = "epoch=7 train:loss=0.4210 validation:loss=0.3984 validation:auc=0.8312"
    metrics = {m.get("Name"): m.get("Regex", "")
               for m in request["AlgorithmSpecification"].get("MetricDefinitions", [])}
    for name, value in (("validation:auc", 0.8312), ("validation:loss", 0.3984)):
        regex = metrics.get(name)
        expect(regex, f"Add a metric definition named {name} (TODO 5c)")
        try:
            match = re.search(regex, sample)
        except re.error as error:
            fail(f"The regex for {name} is invalid: {error}")
        expect(match and match.groups(),
               f"The regex {regex!r} for {name} must capture the number in a line like {sample!r} "
               "(TODO 5c)")
        expect(math.isclose(float(match.group(1)), value),
               f"The regex for {name} captures {match.group(1)!r} from {sample!r}; expected {value} "
               "(TODO 5c)")

    expect(request.get("EnableManagedSpotTraining") is True,
           "Set EnableManagedSpotTraining to true to train on Spot capacity (TODO 5d)")
    stopping = request.get("StoppingCondition", {})
    wait, run = stopping.get("MaxWaitTimeInSeconds"), stopping.get("MaxRuntimeInSeconds", 86400)
    expect(wait is not None and wait >= run,
           f"Managed Spot training needs StoppingCondition.MaxWaitTimeInSeconds, at least "
           f"MaxRuntimeInSeconds ({run}); it is the time to wait for Spot capacity plus the run "
           "time (TODO 5d)")
    checkpoint = request.get("CheckpointConfig", {})
    expect(str(checkpoint.get("S3Uri", "")).startswith("s3://"),
           "Add CheckpointConfig.S3Uri, where SageMaker syncs /opt/ml/checkpoints, so an "
           "interrupted Spot job resumes (TODO 5d)")
    expect(checkpoint.get("LocalPath", "/opt/ml/checkpoints") == "/opt/ml/checkpoints",
           "CheckpointConfig.LocalPath should be /opt/ml/checkpoints, where train.py writes them")
    print("training_job.json is a valid CreateTrainingJob request: string hyperparameters, train "
          "and validation channels, metric definitions, managed Spot training and checkpoints")


{"contract": check_contract, "metrics": check_metrics, "early-stopping": check_early_stopping,
 "checkpoints": check_checkpoints, "job": check_job}[step]()
