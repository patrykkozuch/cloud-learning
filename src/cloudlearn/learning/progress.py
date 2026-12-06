"""Lesson and lab progress."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from cloudlearn.content.models import Course, Lesson
from cloudlearn.db import LabProgress, LessonProgress
from cloudlearn.learning.context import LearningContext
from cloudlearn.learning.review import introduce


def lesson_map(session: Session, course_id: str) -> dict[str, LessonProgress]:
    rows = session.scalars(select(LessonProgress).where(LessonProgress.course_id == course_id))
    return {row.lesson_id: row for row in rows}


def lab_map(session: Session, course_id: str | None = None) -> dict[tuple[str, str], LabProgress]:
    query = select(LabProgress)
    if course_id:
        query = query.where(LabProgress.course_id == course_id)
    return {(row.course_id, row.lab_id): row for row in session.scalars(query)}


def lesson_row(ctx: LearningContext, course: Course, lesson: Lesson) -> LessonProgress:
    row = ctx.session.get(LessonProgress, (course.id, lesson.id))
    if row is None:
        row = LessonProgress(course_id=course.id, lesson_id=lesson.id, started_at=ctx.now)
        ctx.session.add(row)
        ctx.session.flush()
    return row


def lab_row(ctx: LearningContext, course_id: str, lab_id: str) -> LabProgress:
    row = ctx.session.get(LabProgress, (course_id, lab_id))
    if row is None:
        row = LabProgress(course_id=course_id, lab_id=lab_id, started_at=ctx.now)
        ctx.session.add(row)
        ctx.session.flush()
    return row


def complete_lesson(ctx: LearningContext, course: Course, lesson: Lesson) -> tuple[bool, int]:
    """Mark a lesson complete and add its items to reviews.

    When this completes the module, the module's question/card banks are added too.
    Returns (newly_completed, number_of_items_added).
    """
    row = lesson_row(ctx, course, lesson)
    newly = row.completed_at is None
    if newly:
        row.completed_at = ctx.now
    items = [ctx.catalog.items[i] for i in lesson.item_ids if i in ctx.catalog.items]
    module = course.module(lesson.module_id)
    if module:
        done = lesson_map(ctx.session, course.id)
        if all(done.get(le.id) and done[le.id].completed_at for le in module.lessons):
            items += [ctx.catalog.items[i] for i in module.bank_item_ids if i in ctx.catalog.items]
    return newly, introduce(ctx, items)


def next_lesson(session: Session, course: Course) -> Lesson | None:
    done = lesson_map(session, course.id)
    for lesson in course.lessons:
        row = done.get(lesson.id)
        if not row or row.completed_at is None:
            return lesson
    return None


def course_progress(session: Session, course: Course) -> dict[str, int]:
    lessons = lesson_map(session, course.id)
    labs = lab_map(session, course.id)
    return {
        "lessons_done": sum(1 for le in course.lessons if lessons.get(le.id) and lessons[le.id].completed_at),
        "lessons_total": len(course.lessons),
        "labs_done": sum(1 for lab in course.labs if (row := labs.get((course.id, lab.id))) and row.completed_at),
        "labs_total": len(course.labs),
    }
