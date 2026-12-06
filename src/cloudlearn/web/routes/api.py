"""JSON API used by the pages' scripts."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request
from fsrs import Rating
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, inspect, select

from cloudlearn import __version__
from cloudlearn.content.markdown import render_markdown
from cloudlearn.content.models import Course, Item
from cloudlearn.db import (
    Achievement,
    Base,
    ExamAttempt,
    ItemState,
    KeyValue,
    LabProgress,
    LessonProgress,
    Note,
    ReviewLog,
    UTCDateTime,
    XpEvent,
)
from cloudlearn.learning.context import LearningContext
from cloudlearn.learning.exam import save_answer, submit_exam
from cloudlearn.learning.prefs import Preferences, load_preferences, save_preferences
from cloudlearn.learning.progress import complete_lesson, course_progress, lesson_row
from cloudlearn.learning.review import (
    grade,
    log_answer,
    next_due,
    next_practice,
    present,
    queue_summary,
    record_review,
    reveal,
)
from cloudlearn.learning.srs import humanize_interval, rating_from_answer
from cloudlearn.web import cloud
from cloudlearn.web.app import get_state
from cloudlearn.web.routes.common import get_course, get_lesson, lesson_url

router = APIRouter(prefix="/api")

EXPORT_TABLES = [ItemState, ReviewLog, LessonProgress, LabProgress, ExamAttempt, XpEvent, Achievement, Note, KeyValue]


# --------------------------------------------------------------------------- helpers


def summary_dict(ctx: LearningContext, course: str | None = None, module: str | None = None) -> dict[str, Any]:
    summary = queue_summary(ctx, course, module)
    return {**asdict(summary), "total": summary.total}


def exam_question(item: Item, ctx: LearningContext, order: list[int] | None) -> dict[str, Any]:
    """An exam question with the choice order fixed when the attempt started."""
    payload = present(item, ctx)
    if order:
        by_index = {c["index"]: c for c in payload["choices"]}
        payload["choices"] = [by_index[i] for i in order if i in by_index]
    return payload


def finalize_exam(ctx: LearningContext, attempt: ExamAttempt, course: Course) -> dict[str, Any] | None:
    if attempt.submitted_at is not None:
        return None
    submit_exam(ctx, attempt, course)
    rewarder = ctx.rewarder()
    rewarder.add("exam_complete", ref=str(attempt.id), course_id=course.id)
    if attempt.passed:
        rewarder.add("exam_passed", ref=str(attempt.id), course_id=course.id)
    return rewarder.finish()


def _item_or_404(ctx: LearningContext, item_id: str) -> Item:
    item = ctx.catalog.item(item_id)
    if item is None:
        raise HTTPException(404, "This question no longer exists (the course may have changed).")
    return item


# --------------------------------------------------------------------------- reviews


@router.get("/review/next")
def review_next(
    request: Request,
    course: str | None = None,
    module: str | None = None,
    last: str | None = None,
    position: int = 0,
    mode: str = "due",
    exclude: str = "",
) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        wait = None
        if mode == "practice":
            item = next_practice(ctx, course_id=course, module_id=module, exclude=set(filter(None, exclude.split(","))))
        else:
            item, wait = next_due(ctx, course_id=course, module_id=module, last_item_id=last, position=position)
        payload: dict[str, Any] = {"summary": summary_dict(ctx, course, module), "item": None, "wait": wait}
        if item is not None:
            data = present(item, ctx)
            st = session.get(ItemState, item.id)
            data["is_new"] = st is None or not st.reps
            if item.card:
                data["intervals"] = ctx.srs.preview(st or ctx.srs.new_state(item.id, item.course_id, ctx.now), ctx.now)
                data.update(reveal(item))  # the back, shown when you flip the card
            payload["item"] = data
        return payload


class AnswerIn(BaseModel):
    item_id: str
    answer: list[int] | str | None = None
    rating: int | None = Field(None, ge=1, le=4)  # flashcards: self-rating
    confidence: Literal["sure", "unsure"] | None = None
    duration_ms: int | None = Field(None, ge=0, le=3_600_000)
    context: Literal["review", "practice", "lesson"] = "review"


@router.post("/answer")
def answer(request: Request, body: AnswerIn) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        item = _item_or_404(ctx, body.item_id)
        rewarder = ctx.rewarder()
        result: dict[str, Any] = {}
        if item.card:
            if body.rating is None:
                raise HTTPException(422, "rate the card first")
            st = record_review(ctx, item, Rating(body.rating), correct=None, duration_ms=body.duration_ms,
                               context=body.context)
            result["correct"] = None
        else:
            correct = grade(item, body.answer)
            confidence = body.confidence if ctx.prefs.confidence_enabled else None
            first_in_lesson = body.context == "lesson" and not session.scalar(
                select(ReviewLog.id).where(ReviewLog.item_id == item.id, ReviewLog.context == "lesson").limit(1)
            )
            st = record_review(ctx, item, rating_from_answer(correct, confidence), correct=correct,
                               confidence=confidence, duration_ms=body.duration_ms, context=body.context)
            result.update(correct=correct, **reveal(item))
            if body.context == "lesson" and first_in_lesson:
                rewarder.add("lesson_question", ref=item.id, course_id=item.course_id)
        if body.context in ("review", "practice"):
            rewarder.add("review", ref=item.id, course_id=item.course_id)
        result["next_review"] = humanize_interval(st.due - ctx.now)
        result["reward"] = rewarder.finish()
        return result


class SuspendIn(BaseModel):
    suspended: bool = True


@router.post("/items/{item_id}/suspend")
def suspend(request: Request, item_id: str, body: SuspendIn) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        st = session.get(ItemState, item_id)
        if st is None:
            raise HTTPException(404, "This item is not in your reviews yet.")
        st.suspended = body.suspended
        return {"ok": True, "suspended": st.suspended}


# --------------------------------------------------------------------------- lessons


class TestIn(BaseModel):
    course: str
    lesson: str
    phase: Literal["pretest", "posttest"]
    answers: dict[str, list[int] | str | None] = {}


@router.post("/lessons/test")
def lesson_test(request: Request, body: TestIn) -> dict[str, Any]:
    """Grade the lesson's warm-up questions, before (pretest) or after (posttest) the lesson."""
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, body.course)
        lesson = get_lesson(course, body.lesson)
        row = lesson_row(ctx, course, lesson)
        first = (row.pretest_total if body.phase == "pretest" else row.posttest_total) is None
        rewarder = ctx.rewarder()
        results: dict[str, Any] = {}
        correct_count = 0
        items = [i for qid in lesson.meta.pretest if (i := ctx.catalog.item(f"{course.id}:{qid}")) and i.question]
        for item in items:
            given = body.answers.get(item.id)
            ok = bool(given) and grade(item, given)
            correct_count += ok
            if body.phase == "pretest":
                if first:
                    log_answer(ctx, item, correct=ok, context="pretest")
                results[item.id] = {"correct": ok}
            else:
                record_review(ctx, item, rating_from_answer(ok, None), correct=ok, context="posttest")
                results[item.id] = {"correct": ok, **reveal(item)}
            if first:
                rewarder.add(body.phase, ref=item.id, course_id=course.id)
        if body.phase == "pretest" and first:
            row.pretest_correct, row.pretest_total = correct_count, len(items)
        elif body.phase == "posttest":
            row.posttest_correct, row.posttest_total = correct_count, len(items)
        return {
            "results": results,
            "correct": correct_count,
            "total": len(items),
            "pretest": [row.pretest_correct, row.pretest_total] if row.pretest_total is not None else None,
            "reward": rewarder.finish(),
        }


class LessonIn(BaseModel):
    course: str
    lesson: str


@router.post("/lessons/complete")
def lesson_complete(request: Request, body: LessonIn) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, body.course)
        lesson = get_lesson(course, body.lesson)
        newly, added = complete_lesson(ctx, course, lesson)
        rewarder = ctx.rewarder()
        if newly:
            rewarder.add("lesson_complete", ref=lesson.id, course_id=course.id)
        upcoming = course.next_lesson(lesson)
        progress = course_progress(session, course)
        return {
            "newly": newly,
            "added": added,
            "next": lesson_url(course, upcoming) if upcoming else None,
            "next_title": upcoming.title if upcoming else None,
            "course_done": progress["lessons_done"] == progress["lessons_total"],
            "reward": rewarder.finish(),
        }


class NoteIn(BaseModel):
    text: str = Field("", max_length=20_000)


class ReflectIn(NoteIn):
    reflect_id: str


def _save_note(ctx: LearningContext, ref: str, course_id: str, lesson_id: str, kind: str, text: str) -> bool:
    note = ctx.session.get(Note, ref)
    if note is None:
        ctx.session.add(Note(ref=ref, course_id=course_id, lesson_id=lesson_id, kind=kind, text=text,
                             created_at=ctx.now, updated_at=ctx.now))
        return True
    note.text = text
    note.updated_at = ctx.now
    return False


@router.post("/reflect")
def reflect(request: Request, body: ReflectIn) -> dict[str, Any]:
    """Save a self-explanation and show the author's model answer to compare with."""
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, body.reflect_id.split(":", 1)[0])
        block = course.reflects.get(body.reflect_id)
        if block is None:
            raise HTTPException(404, "Unknown reflection prompt.")
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "Write your explanation first.")
        first = _save_note(ctx, block.id, course.id, block.lesson_id, "reflection", text)
        rewarder = ctx.rewarder()
        if first and len(text) >= 20:
            rewarder.add("reflection", ref=block.id, course_id=course.id)
        return {
            "answer_html": render_markdown(block.data.answer) if block.data.answer else None,
            "reward": rewarder.finish(),
        }


class RecallIn(BaseModel):
    course: str
    lesson: str
    text: str | None = Field(None, max_length=20_000)
    score: float | None = Field(None, ge=0, le=1)


@router.post("/recall")
def recall(request: Request, body: RecallIn) -> dict[str, Any]:
    """Free recall at the end of a lesson: save what you remembered, then rate it against the key points."""
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, body.course)
        lesson = get_lesson(course, body.lesson)
        rewarder = ctx.rewarder()
        if body.text is not None and body.text.strip():
            text = body.text.strip()
            first = _save_note(ctx, f"recall:{course.id}:{lesson.id}", course.id, lesson.id, "recall", text)
            if first and len(text) >= 30:
                rewarder.add("recall", ref=lesson.id, course_id=course.id)
        if body.score is not None:
            lesson_row(ctx, course, lesson).recall_score = body.score
        return {"key_points": [render_markdown(k, inline=True) for k in lesson.meta.key_points],
                "reward": rewarder.finish()}


# --------------------------------------------------------------------------- exams


class ExamAnswerIn(BaseModel):
    item_id: str
    answer: list[int] = []
    flagged: bool = False


def _open_attempt(ctx: LearningContext, attempt_id: int) -> ExamAttempt:
    attempt = ctx.session.get(ExamAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(404, "Unknown exam attempt.")
    return attempt


@router.post("/exams/{attempt_id}/answer")
def exam_answer(request: Request, attempt_id: int, body: ExamAnswerIn) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        attempt = _open_attempt(ctx, attempt_id)
        if attempt.submitted_at is not None:
            raise HTTPException(409, "This exam has already been submitted.")
        if (ctx.now - attempt.deadline).total_seconds() > 60:
            raise HTTPException(409, "Time is up for this exam.")
        try:
            save_answer(attempt, body.item_id, body.answer, body.flagged)
        except KeyError:
            raise HTTPException(404, "This question is not part of the exam.") from None
        return {"ok": True}


@router.post("/exams/{attempt_id}/submit")
def exam_submit(request: Request, attempt_id: int) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        attempt = _open_attempt(ctx, attempt_id)
        course = get_course(ctx.catalog, attempt.course_id)
        reward = finalize_exam(ctx, attempt, course)
        return {"redirect": f"/exams/{attempt.id}", "reward": reward}


# --------------------------------------------------------------------------- settings & data


@router.post("/settings")
def update_settings(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    state = get_state(request)
    with state.db.session() as session:
        current = load_preferences(session)
        try:
            prefs = Preferences.model_validate({**current.model_dump(), **body})
        except ValidationError as exc:
            detail = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
            raise HTTPException(422, detail) from exc
        if prefs.timezone:
            try:
                ZoneInfo(prefs.timezone)
            except (ZoneInfoNotFoundError, ValueError):
                raise HTTPException(422, f"Unknown time zone {prefs.timezone!r}.") from None
        save_preferences(session, prefs)
        return {"ok": True, "preferences": prefs.model_dump()}


def _dump(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


@router.get("/export")
def export_data(request: Request) -> Any:
    from fastapi.responses import JSONResponse  # noqa: PLC0415

    state = get_state(request)
    with state.db.session() as session:
        data: dict[str, Any] = {"app": "cloudlearn", "version": __version__, "tables": {}}
        for model in EXPORT_TABLES:
            columns = [c.key for c in inspect(model).columns]
            data["tables"][model.__tablename__] = [
                {c: _dump(getattr(row, c)) for c in columns} for row in session.scalars(select(model))
            ]
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="cloudlearn-{stamp}.json"'})


@router.post("/import")
def import_data(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """Replace all learning data with an export file's contents."""
    if body.get("app") != "cloudlearn" or not isinstance(body.get("tables"), dict):
        raise HTTPException(422, "This is not a CloudLearn export file.")
    state = get_state(request)
    counts: dict[str, int] = {}
    with state.db.session() as session:
        for model in EXPORT_TABLES:
            session.execute(delete(model))
        for model in EXPORT_TABLES:
            rows = body["tables"].get(model.__tablename__, [])
            mapper = inspect(model)
            dates = {c.key for c in mapper.columns if isinstance(c.type, UTCDateTime)}
            names = {c.key for c in mapper.columns}
            for raw in rows:
                values = {k: v for k, v in raw.items() if k in names}
                for key in dates & values.keys():
                    if values[key]:
                        values[key] = datetime.fromisoformat(values[key])
                session.add(model(**values))
            counts[model.__tablename__] = len(rows)
    return {"ok": True, "imported": counts}


class ResetIn(BaseModel):
    confirm: str


@router.post("/reset")
def reset_data(request: Request, body: ResetIn) -> dict[str, Any]:
    if body.confirm != "RESET":
        raise HTTPException(422, 'Type "RESET" to confirm.')
    state = get_state(request)
    with state.db.session() as session:
        for model in Base.__subclasses__():
            session.execute(delete(model))
    return {"ok": True}


@router.post("/content/reload")
def reload_content(request: Request) -> dict[str, Any]:
    catalog = get_state(request).catalogs.reload()
    return {"courses": len(catalog.courses), "errors": [str(e) for e in catalog.errors]}


# --------------------------------------------------------------------------- environment


@router.get("/cloud/status")
async def cloud_status(request: Request) -> dict[str, Any]:
    return await cloud.status(get_state(request).settings.cloud_endpoint)


@router.post("/cloud/reset")
async def cloud_reset(request: Request) -> dict[str, Any]:
    return await cloud.reset(get_state(request).settings.cloud_endpoint)


@router.get("/runner/info")
async def runner_info(request: Request, refresh: bool = False) -> dict[str, Any]:
    info = await get_state(request).runner.info(refresh=refresh)
    return {"up": info is not None, **(info or {})}
