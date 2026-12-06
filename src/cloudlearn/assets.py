"""Download the browser libraries the UI needs, straight from the npm registry.

No Node.js toolchain is required: each package tarball is fetched, checked against
its pinned SHA-512 integrity hash, and only the files the app serves are extracted.

This module only uses the standard library, so the Docker build can run it as a
plain script: ``python assets.py --dest /vendor``.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import shutil
import sys
import tarfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Asset:
    name: str
    version: str
    integrity: str  # npm "dist.integrity" (sha512-<base64>)
    # Mapping of path prefix inside the tarball -> destination path under the vendor dir.
    files: dict[str, str]

    @property
    def url(self) -> str:
        bare = self.name.split("/")[-1]
        return f"https://registry.npmjs.org/{self.name}/-/{bare}-{self.version}.tgz"


ASSETS: tuple[Asset, ...] = (
    Asset(
        "monaco-editor",
        "0.58.0",
        "sha512-Lj5hlfT4zdM5GSG9VxTHslWnwibGBvO6d9Mq/+9zmb1CkTZnib4+uAZUKl1zg+tMHRgY2OGax6hHKZNBtldR1g==",
        {"package/min/vs/": "monaco/vs/"},
    ),
    Asset(
        "@xterm/xterm",
        "6.0.0",
        "sha512-TQwDdQGtwwDt+2cgKDLn0IRaSxYu1tSUjgKarSDkUM0ZNiSRXFpjxEsvc/Zgc5kq5omJ+V0a8/kIM2WD3sMOYg==",
        {"package/lib/xterm.js": "xterm/xterm.js", "package/css/xterm.css": "xterm/xterm.css"},
    ),
    Asset(
        "@xterm/addon-fit",
        "0.11.0",
        "sha512-jYcgT6xtVYhnhgxh3QgYDnnNMYTcf8ElbxxFzX0IZo+vabQqSPAjC3c1wJrKB5E19VwQei89QCiZZP86DCPF7g==",
        {"package/lib/addon-fit.js": "xterm/addon-fit.js"},
    ),
    Asset(
        "alpinejs",
        "3.17.6",
        "sha512-cUjW/G/rjIUy9o/XKnwHFOeQ3+k00p4gs+coaKMxA68Zhs3ZNpMsjTANA0ibsY3hP+9ZnvGVumQzsO1SUQeTRA==",
        {"package/dist/cdn.min.js": "alpine/alpine.min.js"},
    ),
    Asset(
        "mermaid",
        "12.4.1",
        "sha512-8uCLCSeow+N6CrNzAB54lbNFipC1DOPXZeOTeSlfvJaNUohg0A9eebmJNxs4Ik/OyEDqmF2thvyCzkwkmNnTtg==",
        {"package/dist/mermaid.min.js": "mermaid/mermaid.min.js"},
    ),
)

DEFAULT_DEST = Path(__file__).parent / "web" / "static" / "vendor"
STAMP = ".assets-version"


def _stamp_text() -> str:
    return "\n".join(f"{a.name}@{a.version}" for a in ASSETS) + "\n"


def assets_present(dest: Path = DEFAULT_DEST) -> bool:
    stamp = dest / STAMP
    return stamp.is_file() and stamp.read_text() == _stamp_text()


def _download(asset: Asset) -> bytes:
    request = urllib.request.Request(asset.url, headers={"User-Agent": "cloudlearn-assets"})
    with urllib.request.urlopen(request, timeout=300) as response:
        data = response.read()
    algo, _, expected = asset.integrity.partition("-")
    digest = base64.b64encode(hashlib.new(algo, data).digest()).decode()
    if digest != expected:
        raise RuntimeError(f"Integrity check failed for {asset.name}@{asset.version}")
    return data


def _extract(asset: Asset, data: bytes, dest: Path) -> int:
    count = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            for prefix, target in asset.files.items():
                if prefix.endswith("/"):
                    if not member.name.startswith(prefix):
                        continue
                    relative = member.name[len(prefix) :]
                    out = dest / target / relative
                elif member.name == prefix:
                    out = dest / target
                else:
                    continue
                resolved = out.resolve()
                if not str(resolved).startswith(str(dest.resolve())):
                    raise RuntimeError(f"Refusing to extract outside {dest}: {member.name}")
                out.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                assert source is not None
                out.write_bytes(source.read())
                count += 1
    return count


def fetch_assets(dest: Path = DEFAULT_DEST, force: bool = False, quiet: bool = False) -> None:
    dest = dest.resolve()
    if not force and assets_present(dest):
        if not quiet:
            print(f"Frontend assets already present in {dest}")
        return
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for asset in ASSETS:
        if not quiet:
            print(f"  fetching {asset.name}@{asset.version} ...", flush=True)
        files = _extract(asset, _download(asset), dest)
        if files == 0:
            raise RuntimeError(f"No files extracted from {asset.name}")
    (dest / STAMP).write_text(_stamp_text())
    if not quiet:
        print(f"Frontend assets installed in {dest}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    fetch_assets(args.dest, force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
