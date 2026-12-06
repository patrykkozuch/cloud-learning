"""Lab workspaces: one folder per lab, seeded from the lab's ``starter/`` folder."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
HIDDEN_DIRS = {".terraform", "__pycache__", ".git", ".venv", "node_modules", ".pytest_cache"}
MAX_FILE_BYTES = 1_000_000
MAX_ENTRIES = 2_000


class WorkspaceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


class Workspaces:
    def __init__(self, root: Path, course_roots: list[Path]):
        self.root = root.resolve()
        self.course_roots = [p.resolve() for p in course_roots]
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, course: str, lab: str) -> Path:
        if not (SEGMENT_RE.match(course) and SEGMENT_RE.match(lab)):
            raise WorkspaceError("invalid workspace id")
        return self.root / course / lab

    def resolve(self, course: str, lab: str, relative: str) -> Path:
        base = self.path(course, lab)
        relative = relative.strip().lstrip("/")
        if not relative or "\x00" in relative:
            raise WorkspaceError("invalid path")
        target = (base / relative).resolve()
        if not _inside(target, base.resolve()) or target == base.resolve():
            raise WorkspaceError("path escapes the workspace")
        return target

    def _check_starter(self, starter: str | None) -> Path | None:
        if not starter:
            return None
        path = Path(starter).resolve()
        if not any(_inside(path, root) for root in self.course_roots):
            raise WorkspaceError("starter folder must be inside a course folder")
        return path if path.is_dir() else None

    def init(self, course: str, lab: str, starter: str | None, force: bool = False) -> dict[str, Any]:
        base = self.path(course, lab)
        source = self._check_starter(starter)
        if force and base.exists():
            for child in base.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
        created = not base.exists() or not any(base.iterdir())
        base.mkdir(parents=True, exist_ok=True)
        if created and source:
            shutil.copytree(source, base, dirs_exist_ok=True)
        return {"root": str(base), "created": created}

    def tree(self, course: str, lab: str) -> list[dict[str, Any]]:
        base = self.path(course, lab)
        if not base.exists():
            raise WorkspaceError("workspace not initialised", 404)
        entries: list[dict[str, Any]] = []

        def walk(folder: Path) -> None:
            for child in sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                if len(entries) >= MAX_ENTRIES:
                    return
                rel = child.relative_to(base).as_posix()
                if child.is_dir():
                    hidden = child.name in HIDDEN_DIRS
                    entries.append({"path": rel, "type": "dir", "hidden": hidden})
                    if not hidden:
                        walk(child)
                elif child.is_file():
                    stat = child.stat()
                    entries.append({"path": rel, "type": "file", "size": stat.st_size, "mtime": stat.st_mtime_ns})

        walk(base)
        return entries

    def read(self, course: str, lab: str, relative: str) -> tuple[str, int]:
        """Read a text file; returns (content, modification time in ns)."""
        target = self.resolve(course, lab, relative)
        if not target.is_file():
            raise WorkspaceError("file not found", 404)
        if target.stat().st_size > MAX_FILE_BYTES:
            raise WorkspaceError("file is too large to open in the editor", 413)
        data = target.read_bytes()
        if b"\x00" in data[:8192]:
            raise WorkspaceError("binary files cannot be opened in the editor", 415)
        return data.decode("utf-8", errors="replace"), target.stat().st_mtime_ns

    def write(self, course: str, lab: str, relative: str, content: str) -> int:
        """Write a text file; returns its new modification time (ns)."""
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise WorkspaceError("file is too large", 413)
        target = self.resolve(course, lab, relative)
        if target.is_dir():
            raise WorkspaceError("a folder with that name exists", 409)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target.stat().st_mtime_ns

    def mkdir(self, course: str, lab: str, relative: str) -> None:
        self.resolve(course, lab, relative).mkdir(parents=True, exist_ok=True)

    def delete(self, course: str, lab: str, relative: str) -> None:
        target = self.resolve(course, lab, relative)
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        else:
            raise WorkspaceError("file not found", 404)

    def rename(self, course: str, lab: str, source: str, destination: str) -> None:
        src = self.resolve(course, lab, source)
        dst = self.resolve(course, lab, destination)
        if not src.exists():
            raise WorkspaceError("file not found", 404)
        if dst.exists():
            raise WorkspaceError("destination already exists", 409)
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
