"""Schemas for course content files, plus the in-memory objects the loader builds.

File formats (see docs/course-authoring.md):

- ``course.yaml``                        -> :class:`CourseFile`
- ``knowledge/<module>/module.yaml``     -> :class:`ModuleFile`
- ``knowledge/<module>/<lesson>.md``     -> front matter :class:`LessonMeta` + Markdown body
- ``knowledge/<module>/cards.yaml``      -> list of :class:`CardData`
- ``knowledge/<module>/questions.yaml``  -> list of :class:`QuestionData`
- ``labs/<lab>/lab.yaml``                -> :class:`LabFile`
"""

from __future__ import annotations

import hashlib
import re
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Difficulty = Literal["beginner", "intermediate", "advanced"]
LabMode = Literal["guided", "faded", "challenge"]
QuestionType = Literal["single", "multi", "truefalse", "text"]

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
ORDER_PREFIX_RE = re.compile(r"^(\d+)[-_](.+)$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --------------------------------------------------------------------------- course


class Domain(_Strict):
    """A topic area, e.g. an exam domain. Weights drive practice-exam sampling."""

    id: str
    title: str
    weight: float = 1.0
    description: str = ""


class ExamConfig(_Strict):
    title: str = "Practice exam"
    questions: int = Field(20, ge=1, le=500)
    time_limit_minutes: int = Field(30, ge=1, le=600)
    passing_score: int = Field(70, ge=1, le=100)  # percent


class LabAction(_Strict):
    """A button in the lab terminal toolbar that types a command into the terminal."""

    label: str
    command: str
    confirm: bool = False


class LabCheck(_Strict):
    """A shell command run in the lab workspace; exit code 0 means the check passed."""

    name: str
    run: str
    hint: str = ""
    timeout: int | None = Field(None, ge=1, le=3600)


class LabDefaults(_Strict):
    actions: list[LabAction] = []


class CourseFile(_Strict):
    id: str | None = None
    title: str
    short_title: str | None = None
    description: str = ""
    color: str = "#6366f1"
    icon: str = "📘"
    tags: list[str] = []
    domains: list[Domain] = []
    exam: ExamConfig | None = None
    lab_defaults: LabDefaults = LabDefaults()

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        if not re.fullmatch(r"#[0-9a-fA-F]{3,8}", value):
            raise ValueError("color must be a hex colour like #ff9900")
        return value


class ModuleFile(_Strict):
    title: str
    description: str = ""
    domain: str | None = None
    objectives: list[str] = []


class LessonMeta(_Strict):
    title: str
    minutes: int | None = None
    objectives: list[str] = []
    # Key points shown after the free-recall step, so you can check what you remembered.
    key_points: list[str] = []
    # IDs of questions (in this course) to ask before the lesson and again at the end.
    pretest: list[str] = []
    # IDs of labs that practise this lesson.
    labs: list[str] = []
    domain: str | None = None


# --------------------------------------------------------------------------- review items


class Choice(_Strict):
    text: str
    correct: bool = False
    why: str = ""


def _letter_index(value: Any, count: int) -> int:
    if isinstance(value, bool):
        raise ValueError("use letters (A, B, ...) to mark answers")
    if isinstance(value, int):
        index = value - 1  # 1-based numbers
    else:
        text = str(value).strip().upper()
        if len(text) != 1 or text not in string.ascii_uppercase:
            raise ValueError(f"answer {value!r} must be a letter like 'B'")
        index = string.ascii_uppercase.index(text)
    if not 0 <= index < count:
        raise ValueError(f"answer {value!r} does not match any of the {count} choices")
    return index


class QuestionData(_Strict):
    id: str | None = None
    type: QuestionType = "single"
    prompt: str
    choices: list[Choice] = []
    # Letters ("B" or ["A", "C"]) as an alternative to `correct: true` on choices.
    # For true/false questions: true or false.
    answer: Any = None
    # Accepted answers for `text` questions (compared case- and whitespace-insensitively).
    answers: list[str] = []
    explanation: str = ""
    domain: str | None = None
    tags: list[str] = []
    # Set to false to keep a question out of practice exams.
    exam: bool = True
    # Choices are shuffled each time (avoids learning answer positions). Disable for
    # questions like "All of the above".
    shuffle: bool = True

    @field_validator("choices", mode="before")
    @classmethod
    def _plain_choices(cls, value: Any) -> Any:
        if isinstance(value, list):
            return [{"text": str(c)} if not isinstance(c, dict) else c for c in value]
        return value

    @model_validator(mode="after")
    def _normalise(self) -> QuestionData:
        if self.type == "truefalse":
            if not isinstance(self.answer, bool):
                raise ValueError("truefalse questions need `answer: true` or `answer: false`")
            self.choices = [
                Choice(text="True", correct=self.answer is True),
                Choice(text="False", correct=self.answer is False),
            ]
            self.answer = None
            return self
        if self.type == "text":
            if not self.answers:
                raise ValueError("text questions need a non-empty `answers` list")
            return self
        if len(self.choices) < 2:
            raise ValueError("choice questions need at least two choices")
        if self.answer is not None:
            letters = self.answer if isinstance(self.answer, list) else [self.answer]
            marked = {_letter_index(v, len(self.choices)) for v in letters}
            for i, choice in enumerate(self.choices):
                choice.correct = i in marked
            self.answer = None
        correct = sum(c.correct for c in self.choices)
        if self.type == "single" and correct != 1:
            raise ValueError(f"single-answer questions need exactly one correct choice (found {correct})")
        if self.type == "multi" and correct < 1:
            raise ValueError("multi-answer questions need at least one correct choice")
        return self

    @property
    def correct_indices(self) -> list[int]:
        return [i for i, c in enumerate(self.choices) if c.correct]


class CardData(_Strict):
    id: str | None = None
    front: str
    back: str
    domain: str | None = None
    tags: list[str] = []


class ReflectData(_Strict):
    id: str | None = None
    prompt: str
    # The author's model answer, revealed after you write your own explanation.
    answer: str = ""


# --------------------------------------------------------------------------- labs


class LabFile(_Strict):
    title: str
    summary: str = ""
    difficulty: Difficulty = "beginner"
    # Scaffolding level: guided (worked example with gaps) -> faded -> challenge (requirements only).
    mode: LabMode = "guided"
    minutes: int | None = None
    domain: str | None = None
    modules: list[str] = []
    tags: list[str] = []
    objectives: list[str] = []
    # Files to open in the editor when the lab starts.
    open: list[str] = []
    # Toolbar actions; when omitted, the course's lab_defaults.actions are used.
    actions: list[LabAction] | None = None
    checks: list[LabCheck] = []
    hints: list[str] = []


# --------------------------------------------------------------------------- ids


def normalise_text(text: str) -> str:
    return " ".join(text.lower().split())


def auto_id(prefix: str, text: str) -> str:
    digest = hashlib.sha1(normalise_text(text).encode()).hexdigest()[:10]
    return f"{prefix}-{digest}"


def split_order(name: str) -> tuple[int, str]:
    """``"02-networking"`` -> ``(2, "networking")``; names without a prefix sort last."""
    match = ORDER_PREFIX_RE.match(name)
    if match:
        return int(match.group(1)), match.group(2)
    return 10_000, name


# --------------------------------------------------------------------------- runtime objects


@dataclass
class Item:
    """A review item: a question or a flashcard. ``id`` is globally unique (``course:local``)."""

    id: str
    local_id: str
    kind: Literal["question", "card"]
    course_id: str
    module_id: str
    lesson_id: str | None
    domain: str | None
    source: str
    question: QuestionData | None = None
    card: CardData | None = None

    @property
    def tags(self) -> list[str]:
        data = self.question or self.card
        return list(data.tags) if data else []

    @property
    def exam_eligible(self) -> bool:
        return bool(
            self.question and self.question.exam and self.question.type in ("single", "multi", "truefalse")
        )


@dataclass
class Reflect:
    id: str
    course_id: str
    lesson_id: str
    data: ReflectData


@dataclass
class Lesson:
    id: str  # "<module>/<slug>"
    slug: str
    module_id: str
    course_id: str
    meta: LessonMeta
    body: str
    path: Path
    order: int
    item_ids: list[str] = field(default_factory=list)
    reflect_ids: list[str] = field(default_factory=list)
    # One entry per interactive block in the body, in document order (None = invalid block).
    block_ids: list[str | None] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.meta.title


@dataclass
class Module:
    id: str
    course_id: str
    meta: ModuleFile
    path: Path
    order: int
    lessons: list[Lesson] = field(default_factory=list)
    bank_item_ids: list[str] = field(default_factory=list)  # from cards.yaml / questions.yaml

    @property
    def title(self) -> str:
        return self.meta.title

    @property
    def all_item_ids(self) -> list[str]:
        ids = [i for lesson in self.lessons for i in lesson.item_ids]
        return ids + self.bank_item_ids


@dataclass
class Lab:
    id: str
    course_id: str
    meta: LabFile
    path: Path
    order: int
    readme: str
    actions: list[LabAction]

    @property
    def title(self) -> str:
        return self.meta.title

    @property
    def starter_dir(self) -> Path:
        return self.path / "starter"

    @property
    def solution_dir(self) -> Path:
        return self.path / "solution"

    @property
    def workspace_id(self) -> str:
        return f"{self.course_id}/{self.id}"


@dataclass
class Course:
    id: str
    meta: CourseFile
    path: Path
    modules: list[Module] = field(default_factory=list)
    labs: list[Lab] = field(default_factory=list)
    items: dict[str, Item] = field(default_factory=dict)
    reflects: dict[str, Reflect] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.meta.title

    @property
    def short_title(self) -> str:
        return self.meta.short_title or self.meta.title

    def module(self, module_id: str) -> Module | None:
        return next((m for m in self.modules if m.id == module_id), None)

    def lesson(self, lesson_id: str) -> Lesson | None:
        module_id, _, _slug = lesson_id.partition("/")
        module = self.module(module_id)
        if not module:
            return None
        return next((le for le in module.lessons if le.id == lesson_id), None)

    @property
    def lessons(self) -> list[Lesson]:
        return [lesson for module in self.modules for lesson in module.lessons]

    def lab(self, lab_id: str) -> Lab | None:
        return next((lab for lab in self.labs if lab.id == lab_id), None)

    def domain(self, domain_id: str | None) -> Domain | None:
        if not domain_id:
            return None
        return next((d for d in self.meta.domains if d.id == domain_id), None)

    def next_lesson(self, lesson: Lesson) -> Lesson | None:
        lessons = self.lessons
        for i, candidate in enumerate(lessons):
            if candidate.id == lesson.id and i + 1 < len(lessons):
                return lessons[i + 1]
        return None

    def previous_lesson(self, lesson: Lesson) -> Lesson | None:
        lessons = self.lessons
        for i, candidate in enumerate(lessons):
            if candidate.id == lesson.id and i > 0:
                return lessons[i - 1]
        return None


@dataclass
class ContentError:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"
