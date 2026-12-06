"""Helpers shared by the route modules."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import HTTPException

from cloudlearn.content.loader import Catalog
from cloudlearn.content.models import Course, Lab, Lesson


def get_course(catalog: Catalog, course_id: str) -> Course:
    course = catalog.course(course_id)
    if course is None:
        raise HTTPException(404, f"There is no course called “{course_id}”.")
    return course


def get_lesson(course: Course, lesson_id: str) -> Lesson:
    lesson = course.lesson(lesson_id)
    if lesson is None:
        raise HTTPException(404, "This lesson does not exist (it may have been renamed).")
    return lesson


def get_lab(catalog: Catalog, course_id: str, lab_id: str) -> tuple[Course, Lab]:
    course = get_course(catalog, course_id)
    lab = course.lab(lab_id)
    if lab is None:
        raise HTTPException(404, "This lab does not exist (it may have been renamed).")
    return course, lab


def asset_base(course: Course, folder: Path) -> str:
    """URL prefix for images and other files next to a lesson or lab README."""
    try:
        rel = folder.resolve().relative_to(course.path.resolve()).as_posix()
    except ValueError:
        return ""
    return f"/course-assets/{course.id}/{rel}".rstrip("/")


def lesson_url(course: Course, lesson: Lesson) -> str:
    return f"/courses/{course.id}/lessons/{lesson.id}"


def stable_seed(*parts: object) -> int:
    """A deterministic shuffle seed, so a page shows the same choice order when reloaded."""
    return int(hashlib.sha1(":".join(map(str, parts)).encode()).hexdigest()[:8], 16)
