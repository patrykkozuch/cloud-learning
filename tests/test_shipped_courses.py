"""The courses shipped in courses/ load without errors and render without broken blocks."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloudlearn.config import Settings
from cloudlearn.content.loader import Catalog, load_catalog
from cloudlearn.content.markdown import render_document
from cloudlearn.web.app import create_app
from cloudlearn.web.routes.common import lesson_url

SHIPPED = Path(__file__).resolve().parent.parent / "courses"
BROKEN_BLOCK = "⛔ Invalid"


@pytest.fixture(scope="module")
def shipped() -> Catalog:
    return load_catalog([SHIPPED])


def test_shipped_courses_load_without_errors(shipped: Catalog):
    assert not shipped.errors, "\n".join(str(error) for error in shipped.errors)
    assert {"terraform", "aws-saa", "aws-mla"} <= set(shipped.courses)


def test_shipped_lessons_and_lab_instructions_render(shipped: Catalog):
    broken = []
    for course in shipped.courses.values():
        for lesson in course.lessons:
            if BROKEN_BLOCK in render_document(lesson.body, lesson.block_ids).html:
                broken.append(f"{course.id}: lesson {lesson.id}")
        for lab in course.labs:
            if BROKEN_BLOCK in render_document(lab.readme).html:
                broken.append(f"{course.id}: lab {lab.id}")
    assert not broken, "\n".join(broken)


def test_every_lab_has_a_solution_and_its_checks(shipped: Catalog):
    for course in shipped.courses.values():
        for lab in course.labs:
            assert (lab.path / "solution").is_dir(), f"{course.id}/{lab.id} has no solution/"
            for check in lab.meta.checks:
                if "$LAB_DIR/checks/" in check.run:
                    script = check.run.split("$LAB_DIR/", 1)[1].split('"')[0].split()[0]
                    assert (lab.path / script).is_file(), f"{course.id}/{lab.id}: {script} is missing"


def test_every_shipped_page_renders(tmp_path: Path):
    settings = Settings(
        courses_dirs=str(SHIPPED),
        data_dir=tmp_path / "data",
        workspaces_dir=tmp_path / "ws",
        runner_url="http://127.0.0.1:9",  # nothing listens there: the runner is "down"
        cloud_endpoint="",
        allowed_hosts="*",
        content_reload_interval=0,
    )
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        catalog = client.app.state.cl.catalog
        for course in catalog.courses.values():
            urls = [f"/courses/{course.id}"]
            urls += [lesson_url(course, lesson) for lesson in course.lessons]
            urls += [f"/courses/{course.id}/labs/{lab.id}" for lab in course.labs]
            if course.meta.exam:
                urls.append(f"/courses/{course.id}/exam")
            for url in urls:
                response = client.get(url)
                assert response.status_code == 200, (url, response.text[:1000])
                assert BROKEN_BLOCK not in response.text, url
