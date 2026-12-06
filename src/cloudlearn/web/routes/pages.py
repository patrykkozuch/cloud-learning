"""HTML pages."""

from __future__ import annotations

from typing import Any
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from cloudlearn.content.markdown import render_document, render_markdown
from cloudlearn.db import Achievement, ExamAttempt, LabProgress, LessonProgress, Note
from cloudlearn.learning import stats
from cloudlearn.learning.exam import start_exam, time_limit
from cloudlearn.learning.gamification import (
    ACHIEVEMENTS,
    ACHIEVEMENTS_BY_KEY,
    LAB_XP,
    UNASSISTED_BONUS,
    Streak,
)
from cloudlearn.learning.progress import course_progress, lab_map, lesson_map, next_lesson
from cloudlearn.learning.review import present, queue_summary, reveal
from cloudlearn.web.app import get_state, render
from cloudlearn.web.routes.api import exam_question, finalize_exam
from cloudlearn.web.routes.common import (
    asset_base,
    get_course,
    get_lab,
    get_lesson,
    lesson_url,
    stable_seed,
)

router = APIRouter()

ASSET_TYPES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif", ".mp4", ".webm", ".pdf"}


def lesson_status(row: LessonProgress | None) -> str:
    if row is None:
        return "new"
    return "done" if row.completed_at else "started"


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        courses = []
        for course in ctx.catalog.sorted_courses:
            upcoming = next_lesson(session, course)
            courses.append(
                {
                    "course": course,
                    "progress": course_progress(session, course),
                    "next": upcoming,
                    "next_url": lesson_url(course, upcoming) if upcoming else None,
                    "mastery": stats.mastery(ctx, course)["overall"],
                    "due": queue_summary(ctx, course.id).due,
                }
            )
        recent = session.scalars(select(Achievement).order_by(Achievement.unlocked_at.desc()).limit(4)).all()
        return render(
            request,
            ctx,
            "dashboard.html",
            summary=queue_summary(ctx),
            courses=courses,
            heatmap=stats.heatmap(ctx, weeks=53),
            recent_achievements=[(ACHIEVEMENTS_BY_KEY[a.key], a) for a in recent if a.key in ACHIEVEMENTS_BY_KEY],
        )


@router.get("/courses", response_class=HTMLResponse)
def courses_page(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        rows = [
            {"course": c, "progress": course_progress(session, c), "mastery": stats.mastery(ctx, c)["overall"]}
            for c in ctx.catalog.sorted_courses
        ]
        return render(request, ctx, "courses.html", rows=rows, roots=state.settings.course_roots,
                      errors=ctx.catalog.errors)


@router.get("/courses/{course_id}", response_class=HTMLResponse)
def course_page(request: Request, course_id: str) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, course_id)
        lessons = lesson_map(session, course.id)
        labs = lab_map(session, course.id)
        modules = []
        for module in course.modules:
            rows = [{"lesson": le, "status": lesson_status(lessons.get(le.id)), "url": lesson_url(course, le)}
                    for le in module.lessons]
            modules.append(
                {
                    "module": module,
                    "lessons": rows,
                    "done": sum(1 for r in rows if r["status"] == "done"),
                    "items": len(module.all_item_ids),
                    "due": queue_summary(ctx, course.id, module.id).due,
                }
            )
        attempts = session.scalars(
            select(ExamAttempt)
            .where(ExamAttempt.course_id == course.id, ExamAttempt.submitted_at.is_not(None))
            .order_by(ExamAttempt.started_at.desc())
            .limit(5)
        ).all()
        upcoming = next_lesson(session, course)
        return render(
            request,
            ctx,
            "course.html",
            course=course,
            modules=modules,
            labs=[{"lab": lab, "row": labs.get((course.id, lab.id))} for lab in course.labs],
            mastery=stats.mastery(ctx, course),
            summary=queue_summary(ctx, course.id),
            progress=course_progress(session, course),
            next_url=lesson_url(course, upcoming) if upcoming else None,
            next_lesson=upcoming,
            attempts=attempts,
            eligible=sum(1 for i in course.items.values() if i.exam_eligible),
        )


@router.get("/courses/{course_id}/lessons/{module_id}/{slug}", response_class=HTMLResponse)
def lesson_page(request: Request, course_id: str, module_id: str, slug: str) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, course_id)
        lesson = get_lesson(course, f"{module_id}/{slug}")
        module = course.module(module_id)
        row = session.get(LessonProgress, (course.id, lesson.id))
        rendered = render_document(lesson.body, lesson.block_ids, asset_base=asset_base(course, lesson.path.parent))
        notes = {
            n.ref: n
            for n in session.scalars(select(Note).where(Note.course_id == course.id, Note.lesson_id == lesson.id))
        }
        blocks: dict[str, Any] = {}
        for block_id in lesson.block_ids:
            if not block_id:
                continue
            if block_id in course.reflects:
                reflect = course.reflects[block_id]
                note = notes.get(block_id)
                blocks[block_id] = {
                    "kind": "reflect",
                    "id": block_id,
                    "prompt_html": render_markdown(reflect.data.prompt),
                    "saved": note.text if note else "",
                    "answer_html": render_markdown(reflect.data.answer) if note and reflect.data.answer else None,
                }
            elif item := ctx.catalog.item(block_id):
                blocks[block_id] = present(item, ctx, seed=stable_seed(block_id, ctx.today))
                if item.card:  # cards in a lesson are read, not tested
                    blocks[block_id].update(reveal(item))
        pretest_items = [
            item
            for qid in lesson.meta.pretest
            if (item := ctx.catalog.item(f"{course.id}:{qid}")) and item.question
        ]
        recall = notes.get(f"recall:{course.id}:{lesson.id}")
        upcoming = course.next_lesson(lesson)
        previous = course.previous_lesson(lesson)
        page = {
            "course": course.id,
            "lesson": lesson.id,
            "blocks": blocks,
            "pretest": [present(i, ctx, seed=stable_seed(i.id, "pre")) for i in pretest_items],
            "posttest": [present(i, ctx, seed=stable_seed(i.id, "post")) for i in pretest_items],
            "pretestEnabled": ctx.prefs.pretest_enabled,
            "recallEnabled": ctx.prefs.recall_enabled,
            "pretestDone": bool(row and row.pretest_total is not None),
            "pretestScore": [row.pretest_correct, row.pretest_total] if row and row.pretest_total is not None else None,
            "posttestScore": [row.posttest_correct, row.posttest_total]
            if row and row.posttest_total is not None
            else None,
            "completed": bool(row and row.completed_at),
            "recall": recall.text if recall else "",
            "recallScore": row.recall_score if row else None,
            "keyPoints": [render_markdown(k, inline=True) for k in lesson.meta.key_points],
            "nextUrl": lesson_url(course, upcoming) if upcoming else None,
        }
        return render(
            request,
            ctx,
            "lesson.html",
            course=course,
            module=module,
            lesson=lesson,
            html=rendered.html,
            toc=rendered.toc,
            page=page,
            domain=course.domain(lesson.meta.domain),
            labs=[lab for lab_id in lesson.meta.labs if (lab := course.lab(lab_id))],
            previous=previous,
            previous_url=lesson_url(course, previous) if previous else None,
            upcoming=upcoming,
            position=[le.id for le in course.lessons].index(lesson.id) + 1,
        )


@router.get("/review", response_class=HTMLResponse)
def review_page(request: Request, course: str | None = None, module: str | None = None, mode: str = "due") -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course_obj = get_course(ctx.catalog, course) if course else None
        module_obj = course_obj.module(module) if course_obj and module else None
        if module and module_obj is None:
            raise HTTPException(404, "Unknown module.")
        config = {
            "course": course,
            "module": module,
            "mode": "practice" if mode == "practice" else "due",
            "confidence": ctx.prefs.confidence_enabled,
            "typeAnswers": ctx.prefs.type_card_answers,
        }
        return render(request, ctx, "review.html", scope_course=course_obj, scope_module=module_obj, config=config,
                      summary=queue_summary(ctx, course, module))


@router.get("/courses/{course_id}/exam", response_class=HTMLResponse)
def exam_start_page(request: Request, course_id: str) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, course_id)
        if course.meta.exam is None:
            raise HTTPException(404, "This course has no practice exam.")
        attempts = session.scalars(
            select(ExamAttempt).where(ExamAttempt.course_id == course.id).order_by(ExamAttempt.started_at.desc())
        ).all()
        open_attempt = next((a for a in attempts if a.submitted_at is None and a.deadline > ctx.now), None)
        eligible = [i for i in course.items.values() if i.exam_eligible]
        per_domain = {d.id: sum(1 for i in eligible if i.domain == d.id) for d in course.meta.domains}
        return render(
            request,
            ctx,
            "exam_start.html",
            course=course,
            exam=course.meta.exam,
            attempts=[a for a in attempts if a.submitted_at is not None],
            open_attempt=open_attempt,
            eligible=len(eligible),
            minutes=time_limit(course.meta.exam, len(eligible)),
            per_domain=per_domain,
        )


@router.post("/courses/{course_id}/exam")
def exam_start(request: Request, course_id: str) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course = get_course(ctx.catalog, course_id)
        if course.meta.exam is None or not any(i.exam_eligible for i in course.items.values()):
            raise HTTPException(400, "This course has no exam questions yet.")
        attempt = start_exam(ctx, course)
        attempt_id = attempt.id
    return RedirectResponse(f"/exams/{attempt_id}", status_code=303)


@router.get("/exams/{attempt_id}", response_class=HTMLResponse)
def exam_page(request: Request, attempt_id: int) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        attempt = session.get(ExamAttempt, attempt_id)
        if attempt is None:
            raise HTTPException(404, "Unknown exam attempt.")
        course = get_course(ctx.catalog, attempt.course_id)
        reward = None
        if attempt.submitted_at is None and ctx.now > attempt.deadline:
            reward = finalize_exam(ctx, attempt, course)  # time ran out while you were away
        questions = []
        for item_id in attempt.question_ids:
            item = ctx.catalog.item(item_id)
            if item is None or item.question is None:
                continue
            entry = attempt.answers.get(item_id, {})
            question = exam_question(item, ctx, entry.get("order"))
            question["answer"] = entry.get("answer", [])
            question["flagged"] = bool(entry.get("flagged"))
            if attempt.submitted_at is not None:
                question.update(reveal(item))
                question["is_correct"] = sorted(question["answer"]) == sorted(item.question.correct_indices)
                domain = course.domain(item.domain)
                question["domain"] = domain.title if domain else None
            questions.append(question)
        if attempt.submitted_at is None:
            return render(request, ctx, "exam.html", course=course, attempt=attempt, config={
                "id": attempt.id,
                "deadline": attempt.deadline.isoformat(),
                "questions": questions,
                "passing": attempt.passing_score,
            })
        minutes = max(1, round((attempt.submitted_at - attempt.started_at).total_seconds() / 60))
        return render(request, ctx, "exam_result.html", course=course, attempt=attempt, questions=questions,
                      minutes=minutes, reward=reward)


@router.get("/labs", response_class=HTMLResponse)
def labs_page(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        rows = lab_map(session)
        groups = [
            {"course": c, "labs": [{"lab": lab, "row": rows.get((c.id, lab.id))} for lab in c.labs]}
            for c in ctx.catalog.sorted_courses
            if c.labs
        ]
        return render(request, ctx, "labs.html", groups=groups, lab_xp=LAB_XP, bonus=UNASSISTED_BONUS)


@router.get("/courses/{course_id}/labs/{lab_id}", response_class=HTMLResponse)
def lab_page(request: Request, course_id: str, lab_id: str) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        course, lab = get_lab(ctx.catalog, course_id, lab_id)
        row = session.get(LabProgress, (course.id, lab.id))
        revealed = row.hints_revealed if row else 0
        readme = render_document(lab.readme, None, asset_base=asset_base(course, lab.path))
        config = {
            "course": course.id,
            "lab": lab.id,
            "title": lab.title,
            "open": lab.meta.open,
            "actions": [a.model_dump() for a in lab.actions],
            "checks": [c.name for c in lab.meta.checks],
            "hintsTotal": len(lab.meta.hints),
            "hints": [render_markdown(h) for h in lab.meta.hints[:revealed]],
            "hasSolution": lab.solution_dir.is_dir(),
            "solutionViewed": bool(row and row.solution_viewed),
            "completed": bool(row and row.completed_at),
            "lastResults": (row.last_results if row else None) or [],
            "xp": LAB_XP.get(lab.meta.difficulty, 50),
            "bonus": UNASSISTED_BONUS,
        }
        return render(request, ctx, "lab.html", course=course, lab=lab, readme_html=readme.html, config=config,
                      domain=course.domain(lab.meta.domain))


@router.get("/stats", response_class=HTMLResponse)
def stats_page(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        return render(
            request,
            ctx,
            "stats.html",
            totals=stats.totals(ctx),
            heatmap=stats.heatmap(ctx, weeks=53),
            per_day=stats.reviews_per_day(ctx, 30),
            forecast=stats.forecast(ctx, 14),
            calibration=stats.calibration(ctx),
            retention=stats.retention(ctx),
            streak=Streak.load(session).display(ctx.today),
            mastery=[{"course": c, **stats.mastery(ctx, c)} for c in ctx.catalog.sorted_courses],
        )


@router.get("/achievements", response_class=HTMLResponse)
def achievements_page(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        unlocked = {a.key: a.unlocked_at for a in session.scalars(select(Achievement))}
        items = [{"def": a, "unlocked_at": unlocked.get(a.key)} for a in ACHIEVEMENTS]
        return render(request, ctx, "achievements.html", achievements=items,
                      unlocked=sum(1 for i in items if i["unlocked_at"]))


@router.get("/notes", response_class=HTMLResponse)
def notes_page(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        catalog = ctx.catalog
        groups: list[dict[str, Any]] = []
        by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for note in session.scalars(select(Note).order_by(Note.course_id, Note.lesson_id, Note.created_at)):
            course = catalog.course(note.course_id)
            lesson = course.lesson(note.lesson_id) if course else None
            key = (note.course_id, note.lesson_id)
            if key not in by_key:
                by_key[key] = {
                    "course": course,
                    "course_id": note.course_id,
                    "lesson": lesson,
                    "lesson_id": note.lesson_id,
                    "url": lesson_url(course, lesson) if course and lesson else None,
                    "notes": [],
                }
                groups.append(by_key[key])
            reflect = course.reflects.get(note.ref) if course else None
            by_key[key]["notes"].append(
                {"note": note, "prompt_html": render_markdown(reflect.data.prompt) if reflect else None}
            )
        return render(request, ctx, "notes.html", groups=groups)


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> Response:
    state = get_state(request)
    with state.db.session() as session:
        ctx = state.context(session)
        return render(
            request,
            ctx,
            "settings.html",
            timezones=sorted(available_timezones()),
            settings=state.settings,
            errors=ctx.catalog.errors,
            courses=ctx.catalog.sorted_courses,
        )


@router.get("/course-assets/{course_id}/{path:path}")
def course_asset(request: Request, course_id: str, path: str) -> Response:
    course = get_course(get_state(request).catalog, course_id)
    root = course.path.resolve()
    target = (root / path).resolve()
    if (
        not target.is_relative_to(root)
        or target.suffix.lower() not in ASSET_TYPES
        or not target.is_file()
        or "solution" in target.relative_to(root).parts
    ):
        raise HTTPException(404, "not found")
    return FileResponse(
        target,
        headers={
            "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )
