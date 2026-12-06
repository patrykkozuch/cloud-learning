"""Install the lab runner's command-line tools: Terraform, terraform-ls and AWS CLI v2.

Each download is pinned to a version and checked against its SHA-256 hash before anything
is unpacked. Only the standard library is used, so this runs in a bare Python image without
curl or unzip:

    python install-tools.py              # everything, into /usr/local
    python install-tools.py terraform    # just one tool

To upgrade a tool, change its version and both hashes below. HashiCorp publishes the hashes
in each release's SHA256SUMS file. For the AWS CLI, download the two versioned zips
(awscli-exe-linux-{x86_64,aarch64}-VERSION.zip) and hash them yourself.
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

TOOLS = {
    "terraform": {
        "version": "1.17.3",
        "url": "https://releases.hashicorp.com/terraform/{version}/terraform_{version}_linux_{goarch}.zip",
        "sha256": {
            "amd64": "c020da3e2b9e6ab1484119034bfe4233aa2b1669fc10e2455edded020ccd0510",
            "arm64": "f776c79bfd8ab9c2ddef36a2a2c27b8b44f9cd0ab56f7e6ce1e39e5884a985db",
        },
    },
    "terraform-ls": {
        "version": "0.39.1",
        "url": "https://releases.hashicorp.com/terraform-ls/{version}/terraform-ls_{version}_linux_{goarch}.zip",
        "sha256": {
            "amd64": "fe2a158e4a1a8ec8047dae9e06c439b468412aa579929ba28b2e1258cedef9c0",
            "arm64": "a72a6d9f72580cfc30cc06d3c973fd5f55790f62e3ddb195998435070d9af36d",
        },
    },
    "aws": {
        "version": "2.43.3",
        "url": "https://awscli.amazonaws.com/awscli-exe-linux-{machine}-{version}.zip",
        "sha256": {
            "amd64": "9308a3d27aa5f34985ed59ff79bfd29b5378d407eee9d507f86e8f8da5a17919",
            "arm64": "e73c277e4e1f3e374092915ab9eaff6622578fae64ea4bb27dbdf073acf20ca7",
        },
    },
}

ARCHES = {"x86_64": ("amd64", "x86_64"), "amd64": ("amd64", "x86_64"), "aarch64": ("arm64", "aarch64"), "arm64": ("arm64", "aarch64")}


def download(name: str, goarch: str, machine: str) -> bytes:
    tool = TOOLS[name]
    url = tool["url"].format(version=tool["version"], goarch=goarch, machine=machine)
    print(f"downloading {url}", flush=True)
    with urllib.request.urlopen(url, timeout=300) as response:
        data = response.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != tool["sha256"][goarch]:
        sys.exit(f"error: {url} has SHA-256 {digest}, expected {tool['sha256'][goarch]}")
    return data


def unzip(data: bytes, dest: Path) -> None:
    """Extract a zip archive, keeping file modes (zipfile alone drops the executable bit)."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            path = Path(archive.extract(info, dest))
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                path.chmod(mode)


def install(name: str, prefix: Path, goarch: str, machine: str) -> None:
    data = download(name, goarch, machine)
    with tempfile.TemporaryDirectory() as tmp:
        unzip(data, Path(tmp))
        if name == "aws":
            # The bundle ships its own installer: binaries in PREFIX/aws-cli, links in PREFIX/bin.
            subprocess.run(
                [f"{tmp}/aws/install", "--install-dir", str(prefix / "aws-cli"), "--bin-dir", str(prefix / "bin"), "--update"],
                check=True,
            )
        else:
            target = prefix / "bin" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(f"{tmp}/{name}", target)
            target.chmod(0o755)


def main() -> None:
    names = sys.argv[1:] or list(TOOLS)
    unknown = [n for n in names if n not in TOOLS]
    if unknown:
        sys.exit(f"error: unknown tool(s) {', '.join(unknown)}; choose from {', '.join(TOOLS)}")
    machine = platform.machine().lower()
    if machine not in ARCHES:
        sys.exit(f"error: unsupported CPU architecture {machine}")
    goarch, aws_machine = ARCHES[machine]
    prefix = Path(os.environ.get("PREFIX", "/usr/local"))
    for name in names:
        install(name, prefix, goarch, aws_machine)
    print("installed:", ", ".join(f"{n} {TOOLS[n]['version']}" for n in names))


if __name__ == "__main__":
    main()
