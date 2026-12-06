"""Load courses from disk into an in-memory :class:`Catalog`.

Layout of one course (folder names may carry an ordering prefix like ``01-``)::

    <course>/
      course.yaml
      knowledge/
        01-<module>/
          module.yaml            (optional)
          01-<lesson>.md         (front matter + Markdown, may embed question/card/reflect blocks)
          cards.yaml             (optional bank of flashcards)
          questions.yaml         (optional bank of questions)
      labs/
        01-<lab>/
          lab.yaml
          README.md              (instructions)
          starter/  solution/  checks/

Errors never stop the app: they are collected in ``Catalog.errors`` and shown in the UI.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from cloudlearn.content.markdown import extract_blocks, split_front_matter
from cloudlearn.content.models import (
    SLUG_RE,
    CardData,
    ContentError,
    Course,
    CourseFile,
    Item,
    Lab,
    LabFile,
    Lesson,
    LessonMeta,
    Module,
    ModuleFile,
    QuestionData,
    Reflect,
    ReflectData,
    auto_id,
    split_order,
)

IGNORED_DIRS = {".git", ".terraform", "node_modules", "__pycache__", ".venv"}


def _format_validation(exc: ValidationError) -> str:
    parts = []
    for error in exc.errors():
        loc = ".".join(str(p) for p in error["loc"])
        message = error["msg"].removeprefix("Value error, ")
        parts.append(f"{loc}: {message}" if loc else message)
    return "; ".join(parts)


def _read_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@dataclass
class Catalog:
    courses: dict[str, Course] = field(default_factory=dict)
    items: dict[str, Item] = field(default_factory=dict)
    errors: list[ContentError] = field(default_factory=list)
    loaded_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def course(self, course_id: str) -> Course | None:
        return self.courses.get(course_id)

    def item(self, item_id: str) -> Item | None:
        return self.items.get(item_id)

    @property
    def sorted_courses(self) -> list[Course]:
        return sorted(self.courses.values(), key=lambda c: c.title.lower())


class _CourseLoader:
    def __init__(self, root: Path, path: Path, errors: list[ContentError]):
        self.root = root
        self.path = path
        self.errors = errors
        self.course: Course | None = None

    def rel(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root.parent))
        except ValueError:
            return str(path)

    def error(self, path: Path, message: str) -> None:
        self.errors.append(ContentError(self.rel(path), message))

    # ------------------------------------------------------------------ course

    def load(self) -> Course | None:
        course_file = self.path / "course.yaml"
        try:
            meta = CourseFile.model_validate(_read_yaml(course_file) or {})
        except ValidationError as exc:
            self.error(course_file, _format_validation(exc))
            return None
        except (yaml.YAMLError, OSError) as exc:
            self.error(course_file, f"cannot read: {exc}")
            return None
        course_id = meta.id or self.path.name
        if not SLUG_RE.match(course_id):
            self.error(course_file, f"course id {course_id!r} must be lowercase letters, digits, '-' or '_'")
            return None
        self.course = Course(id=course_id, meta=meta, path=self.path)
        self._load_knowledge()
        self._load_labs()
        self._cross_check()
        return self.course

    # ------------------------------------------------------------------ helpers

    def _ordered_children(self, folder: Path, *, dirs: bool) -> list[tuple[int, str, Path]]:
        if not folder.is_dir():
            return []
        entries = []
        for child in folder.iterdir():
            if child.name.startswith(".") or child.name in IGNORED_DIRS:
                continue
            if dirs != child.is_dir():
                continue
            stem = child.name if dirs else child.stem
            order, slug = split_order(stem)
            entries.append((order, slug, child))
        entries.sort(key=lambda e: (e[0], e[1]))
        return entries

    def _register_item(
        self,
        *,
        kind: str,
        raw: dict[str, Any],
        module: Module,
        lesson: Lesson | None,
        source: Path,
        where: str,
    ) -> str | None:
        assert self.course is not None
        try:
            if kind == "question":
                data: QuestionData | CardData = QuestionData.model_validate(raw)
                text = data.prompt
            else:
                data = CardData.model_validate(raw)
                text = data.front
        except ValidationError as exc:
            self.error(source, f"{where}: {_format_validation(exc)}")
            return None
        local_id = data.id or auto_id("q" if kind == "question" else "c", text)
        if not SLUG_RE.match(local_id):
            self.error(source, f"{where}: id {local_id!r} must be lowercase letters, digits, '-' or '_'")
            return None
        global_id = f"{self.course.id}:{local_id}"
        if global_id in self.course.items:
            other = self.course.items[global_id].source
            self.error(source, f"{where}: duplicate item id {local_id!r} (also in {other}); add an explicit `id`")
            return None
        domain = data.domain or (lesson.meta.domain if lesson else None) or module.meta.domain
        self.course.items[global_id] = Item(
            id=global_id,
            local_id=local_id,
            kind=kind,  # type: ignore[arg-type]
            course_id=self.course.id,
            module_id=module.id,
            lesson_id=lesson.id if lesson else None,
            domain=domain,
            source=self.rel(source),
            question=data if isinstance(data, QuestionData) else None,
            card=data if isinstance(data, CardData) else None,
        )
        return global_id

    # ------------------------------------------------------------------ knowledge

    def _load_knowledge(self) -> None:
        assert self.course is not None
        for order, slug, folder in self._ordered_children(self.path / "knowledge", dirs=True):
            if not SLUG_RE.match(slug):
                self.error(folder, f"module folder name {slug!r} must be lowercase letters, digits, '-' or '_'")
                continue
            module_meta = ModuleFile(title=slug.replace("-", " ").replace("_", " ").title())
            module_file = folder / "module.yaml"
            if module_file.exists():
                try:
                    module_meta = ModuleFile.model_validate(_read_yaml(module_file) or {})
                except ValidationError as exc:
                    self.error(module_file, _format_validation(exc))
                except yaml.YAMLError as exc:
                    self.error(module_file, f"invalid YAML: {exc}")
            if self.course.module(slug):
                self.error(folder, f"duplicate module id {slug!r}")
                continue
            module = Module(id=slug, course_id=self.course.id, meta=module_meta, path=folder, order=order)
            self.course.modules.append(module)
            for lesson_order, lesson_slug, lesson_path in self._ordered_children(folder, dirs=False):
                if lesson_path.suffix.lower() != ".md" or lesson_path.name.lower() == "readme.md":
                    continue
                self._load_lesson(module, lesson_order, lesson_slug, lesson_path)
            for bank_name, kind in (("cards", "card"), ("questions", "question")):
                for suffix in (".yaml", ".yml"):
                    bank = folder / f"{bank_name}{suffix}"
                    if bank.exists():
                        self._load_bank(module, bank, kind)

    def _load_lesson(self, module: Module, order: int, slug: str, path: Path) -> None:
        assert self.course is not None
        if not SLUG_RE.match(slug):
            self.error(path, f"lesson file name {slug!r} must be lowercase letters, digits, '-' or '_'")
            return
        try:
            front, body = split_front_matter(path.read_text(encoding="utf-8"))
            meta = LessonMeta.model_validate(front)
        except ValidationError as exc:
            self.error(path, f"front matter: {_format_validation(exc)}")
            return
        except (ValueError, yaml.YAMLError, OSError) as exc:
            self.error(path, f"cannot read lesson: {exc}")
            return
        lesson = Lesson(
            id=f"{module.id}/{slug}",
            slug=slug,
            module_id=module.id,
            course_id=self.course.id,
            meta=meta,
            body=body,
            path=path,
            order=order,
        )
        block_ids: list[str | None] = []
        for block in extract_blocks(body):
            where = f"line {block.line} ({block.kind} block)"
            if block.data is None:
                self.error(path, f"{where}: {block.error}")
                block_ids.append(None)
                continue
            if block.kind == "reflect":
                block_ids.append(self._register_reflect(lesson, block.data, path, where))
                continue
            item_id = self._register_item(
                kind=block.kind, raw=block.data, module=module, lesson=lesson, source=path, where=where
            )
            block_ids.append(item_id)
            if item_id:
                lesson.item_ids.append(item_id)
        lesson.block_ids = block_ids
        module.lessons.append(lesson)

    def _register_reflect(self, lesson: Lesson, raw: dict[str, Any], path: Path, where: str) -> str | None:
        assert self.course is not None
        try:
            data = ReflectData.model_validate(raw)
        except ValidationError as exc:
            self.error(path, f"{where}: {_format_validation(exc)}")
            return None
        reflect_id = f"{self.course.id}:{data.id or auto_id('r', data.prompt)}"
        if reflect_id in self.course.reflects:
            self.error(path, f"{where}: duplicate reflect block (same prompt); add an explicit `id`")
            return None
        self.course.reflects[reflect_id] = Reflect(reflect_id, self.course.id, lesson.id, data)
        lesson.reflect_ids.append(reflect_id)
        return reflect_id

    def _load_bank(self, module: Module, path: Path, kind: str) -> None:
        try:
            raw = _read_yaml(path) or []
        except yaml.YAMLError as exc:
            self.error(path, f"invalid YAML: {exc}")
            return
        if not isinstance(raw, list):
            self.error(path, f"expected a list of {kind}s")
            return
        for index, entry in enumerate(raw, start=1):
            if not isinstance(entry, dict):
                self.error(path, f"entry {index}: expected a mapping")
                continue
            item_id = self._register_item(
                kind=kind, raw=entry, module=module, lesson=None, source=path, where=f"entry {index}"
            )
            if item_id:
                module.bank_item_ids.append(item_id)

    # ------------------------------------------------------------------ labs

    def _load_labs(self) -> None:
        assert self.course is not None
        for order, slug, folder in self._ordered_children(self.path / "labs", dirs=True):
            lab_file = folder / "lab.yaml"
            if not lab_file.exists():
                continue
            if not SLUG_RE.match(slug):
                self.error(folder, f"lab folder name {slug!r} must be lowercase letters, digits, '-' or '_'")
                continue
            try:
                meta = LabFile.model_validate(_read_yaml(lab_file) or {})
            except ValidationError as exc:
                self.error(lab_file, _format_validation(exc))
                continue
            except yaml.YAMLError as exc:
                self.error(lab_file, f"invalid YAML: {exc}")
                continue
            if self.course.lab(slug):
                self.error(folder, f"duplicate lab id {slug!r}")
                continue
            readme_path = folder / "README.md"
            readme = readme_path.read_text(encoding="utf-8") if readme_path.exists() else meta.summary
            actions = meta.actions if meta.actions is not None else list(self.course.meta.lab_defaults.actions)
            self.course.labs.append(
                Lab(id=slug, course_id=self.course.id, meta=meta, path=folder, order=order, readme=readme, actions=actions)
            )

    # ------------------------------------------------------------------ cross references

    def _cross_check(self) -> None:
        course = self.course
        assert course is not None
        domain_ids = {d.id for d in course.meta.domains}
        if domain_ids:
            for item in course.items.values():
                if item.domain and item.domain not in domain_ids:
                    self.error(Path(item.source), f"item {item.local_id!r}: unknown domain {item.domain!r}")
        for lesson in course.lessons:
            for qid in lesson.meta.pretest:
                item = course.items.get(f"{course.id}:{qid}")
                if not item or not item.question or item.question.type == "text":
                    self.error(lesson.path, f"pretest {qid!r} must be the id of a choice question in this course")
            for lab_id in lesson.meta.labs:
                if not course.lab(lab_id):
                    self.error(lesson.path, f"unknown lab {lab_id!r}")
        for lab in course.labs:
            for module_id in lab.meta.modules:
                if not course.module(module_id):
                    self.error(lab.path / "lab.yaml", f"unknown module {module_id!r}")
            if lab.meta.domain and domain_ids and lab.meta.domain not in domain_ids:
                self.error(lab.path / "lab.yaml", f"unknown domain {lab.meta.domain!r}")
            for name in lab.meta.open:
                if not (lab.starter_dir / name).exists():
                    self.error(lab.path / "lab.yaml", f"`open` file {name!r} is not in starter/")


def find_course_dirs(roots: Iterable[Path]) -> list[tuple[Path, Path]]:
    found = []
    for root in roots:
        if (root / "course.yaml").is_file():
            found.append((root.parent, root))
            continue
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.is_dir() and (child / "course.yaml").is_file():
                found.append((root, child))
    return found


def load_catalog(roots: Iterable[Path]) -> Catalog:
    catalog = Catalog()
    for root, path in find_course_dirs(roots):
        course = _CourseLoader(root, path, catalog.errors).load()
        if course is None:
            continue
        if course.id in catalog.courses:
            catalog.errors.append(ContentError(str(path), f"duplicate course id {course.id!r}; skipped"))
            continue
        catalog.courses[course.id] = course
        catalog.items.update(course.items)
    return catalog


def _signature(roots: Iterable[Path]) -> tuple[int, int, int]:
    count = newest = size = 0
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
            for name in filenames:
                try:
                    stat = os.stat(os.path.join(dirpath, name))
                except OSError:
                    continue
                count += 1
                size += stat.st_size
                newest = max(newest, stat.st_mtime_ns)
            count += 1  # directories matter too (renames)
    return count, newest, size


class CatalogManager:
    """Holds the current catalog and reloads it when course files change."""

    def __init__(self, roots: list[Path], reload_interval: float = 2.0):
        self.roots = roots
        self.reload_interval = reload_interval
        self._catalog: Catalog | None = None
        self._signature: tuple[int, int, int] | None = None
        self._checked = 0.0
        self._lock = threading.Lock()

    def get(self) -> Catalog:
        now = time.monotonic()
        stale = self._catalog is None or (self.reload_interval > 0 and now - self._checked >= self.reload_interval)
        if stale:
            with self._lock:
                if self._catalog is None or now - self._checked >= self.reload_interval:
                    signature = _signature(self.roots)
                    if self._catalog is None or signature != self._signature:
                        self._catalog = load_catalog(self.roots)
                        self._signature = signature
                    self._checked = now
        assert self._catalog is not None
        return self._catalog

    def reload(self) -> Catalog:
        with self._lock:
            self._catalog = load_catalog(self.roots)
            self._signature = _signature(self.roots)
            self._checked = time.monotonic()
            return self._catalog
