"""Helpers for lab check scripts.

Check scripts run inside the lab runner, with the lab workspace as the working
directory and these environment variables set:

- ``WORKSPACE``: absolute path of the learner's workspace
- ``LAB_DIR``: absolute path of the lab folder in the course (for ``checks/`` files)
- ``AWS_ENDPOINT_URL`` and credentials pointing at the AWS emulator

A check passes when the script exits with status 0. Use :func:`expect` / :func:`fail`
to stop with a message the learner will see::

    from cloudlearn.checks import aws, expect, terraform_output

    bucket = terraform_output("bucket_name")
    status = aws("s3").get_bucket_versioning(Bucket=bucket).get("Status")
    expect(status == "Enabled", f"Versioning on {bucket} is {status or 'not set'}")
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn


class CheckFailed(SystemExit):
    pass


def fail(message: str) -> NoReturn:
    """Stop the check with a failure message."""
    print(message, flush=True)
    raise CheckFailed(1)


def expect(condition: object, message: str) -> None:
    """Fail with ``message`` unless ``condition`` is truthy."""
    if not condition:
        fail(message)


def workspace() -> Path:
    return Path(os.environ.get("WORKSPACE", os.getcwd()))


def read_file(relative: str) -> str:
    path = workspace() / relative
    expect(path.is_file(), f"File {relative} does not exist")
    return path.read_text(encoding="utf-8")


def aws(service: str, **kwargs: Any) -> Any:
    """A boto3 client configured from the environment (pointing at the emulator)."""
    try:
        import boto3
    except ImportError:  # pragma: no cover - the runner image always has boto3
        fail("boto3 is not installed in this environment")
    return boto3.client(service, **kwargs)


def _terraform_json(*args: str) -> Any:
    result = subprocess.run(
        ["terraform", *args, "-json"],
        cwd=workspace(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        fail(f"`terraform {' '.join(args)}` failed:\n{result.stderr.strip() or result.stdout.strip()}")
    return json.loads(result.stdout or "{}")


def terraform_outputs() -> dict[str, Any]:
    """All Terraform outputs as ``{name: value}``."""
    return {name: data.get("value") for name, data in _terraform_json("output").items()}


def terraform_output(name: str) -> Any:
    outputs = terraform_outputs()
    expect(name in outputs, f"Terraform output `{name}` not found. Did you declare it and run apply?")
    return outputs[name]


def terraform_state() -> dict[str, Any]:
    """The parsed output of ``terraform show -json``."""
    return _terraform_json("show")


def terraform_resources(resource_type: str | None = None) -> list[dict[str, Any]]:
    """Resources in the current state (including child modules), optionally filtered by type."""
    state = terraform_state()
    found: list[dict[str, Any]] = []

    def walk(module: dict[str, Any]) -> None:
        for resource in module.get("resources", []):
            if resource_type is None or resource.get("type") == resource_type:
                found.append(resource)
        for child in module.get("child_modules", []):
            walk(child)

    walk(state.get("values", {}).get("root_module", {}))
    return found


if __name__ == "__main__":  # pragma: no cover
    sys.exit(print(__doc__))
