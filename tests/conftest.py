from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cloudlearn.content.loader import Catalog, load_catalog
from cloudlearn.content.scaffold import create_course
from cloudlearn.db import Database
from cloudlearn.learning.context import LearningContext

COURSE_YAML = """\
title: Test Course
short_title: Test
domains:
  - {id: alpha, title: Alpha, weight: 70}
  - {id: beta, title: Beta, weight: 30}
exam:
  questions: 10
  time_limit_minutes: 10
  passing_score: 60
"""

LESSON = """\
---
title: Lesson one
key_points: [Point A, Point B]
pretest: [pre-1]
---

Intro text.

```question
id: pre-1
prompt: What is 1 + 1?
choices: ["1", "2", "3"]
answer: B
explanation: Basic arithmetic.
```

```card
front: Capital of France?
back: Paris
```

```reflect
prompt: Why?
answer: Because.
```
"""


def make_questions(domain: str, count: int, prefix: str) -> str:
    lines = []
    for i in range(count):
        lines.append(f"- id: {prefix}-{i}\n  prompt: {prefix} question {i}\n  domain: {domain}\n"
                     f"  choices: [yes, no]\n  answer: A\n")
    return "".join(lines)


@pytest.fixture
def course_root(tmp_path: Path) -> Path:
    root = tmp_path / "courses"
    course = root / "test"
    module = course / "knowledge" / "01-basics"
    module.mkdir(parents=True)
    (course / "course.yaml").write_text(COURSE_YAML)
    (module / "module.yaml").write_text("title: Basics\ndomain: alpha\n")
    (module / "01-one.md").write_text(LESSON)
    (module / "questions.yaml").write_text(make_questions("alpha", 12, "a") + make_questions("beta", 3, "b"))
    lab = course / "labs" / "01-hello"
    (lab / "starter").mkdir(parents=True)
    (lab / "starter" / "main.tf").write_text("# todo\n")
    (lab / "lab.yaml").write_text(
        "title: Hello\nopen: [main.tf]\nchecks:\n  - name: ok\n    run: 'true'\n  - name: bad\n    run: 'false'\n"
    )
    create_course(root, "scaffolded")
    return root


@pytest.fixture
def catalog(course_root: Path) -> Catalog:
    cat = load_catalog([course_root])
    assert not cat.errors, [str(e) for e in cat.errors]
    return cat


@pytest.fixture
def db(tmp_path: Path) -> Database:
    return Database(f"sqlite:///{tmp_path / 'test.db'}")


@pytest.fixture
def make_ctx(db: Database, catalog: Catalog):
    sessions = []

    def factory(now: datetime | None = None) -> LearningContext:
        cm = db.session()
        session = cm.__enter__()
        sessions.append(cm)
        return LearningContext.create(session, catalog, ZoneInfo("Europe/Warsaw"), now or datetime.now(UTC))

    yield factory
    for cm in sessions:
        cm.__exit__(None, None, None)
