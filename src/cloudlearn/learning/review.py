"""Review items: grading, presentation and the review queue.

The queue implements:
- spacing (FSRS due dates),
- interleaving (avoid two items from the same module in a row; mix new items in),
- successive relearning (a failed item returns within the same session after a short delay).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from fsrs import Rating, State
from sqlalchemy import func, select

from cloudlearn.content.markdown import render_markdown
from cloudlearn.content.models import Item, normalise_text
from cloudlearn.db import ItemState, ReviewLog
from cloudlearn.learning.context import LearningContext

NEW_ITEM_EVERY = 4  # show a new item every N items when reviews are also due
LEARN_AHEAD = timedelta(minutes=20)  # how long we wait for relearning items before ending a session


# --------------------------------------------------------------------------- grading


def grade(item: Item, answer: Any) -> bool:
    question = item.question
    if question is None:
        raise ValueError("only questions can be auto-graded")
    if question.type == "text":
        given = normalise_text(str(answer or ""))
        return any(given == normalise_text(accepted) for accepted in question.answers)
    if not isinstance(answer, (list, tuple, set)):
        return False
    try:
        selected = {int(i) for i in answer}
    except (TypeError, ValueError):
        return False
    return selected == set(question.correct_indices)


def introduce(ctx: LearningContext, items: list[Item]) -> int:
    """Add items to the review queue (no-op for items already there)."""
    if not items:
        return 0
    existing = set(ctx.session.scalars(select(ItemState.item_id).where(ItemState.item_id.in_([i.id for i in items]))))
    added = 0
    for item in items:
        if item.id not in existing:
            ctx.session.add(ctx.srs.new_state(item.id, item.course_id, ctx.now))
            existing.add(item.id)
            added += 1
    ctx.session.flush()
    return added


def record_review(
    ctx: LearningContext,
    item: Item,
    rating: Rating,
    *,
    correct: bool | None,
    confidence: str | None = None,
    duration_ms: int | None = None,
    context: str = "review",
) -> ItemState:
    state = ctx.session.get(ItemState, item.id)
    if state is None:
        state = ctx.srs.new_state(item.id, item.course_id, ctx.now)
        ctx.session.add(state)
    first = (state.reps or 0) == 0
    ctx.srs.review(state, rating, ctx.now)
    ctx.session.add(
        ReviewLog(
            item_id=item.id,
            course_id=item.course_id,
            reviewed_at=ctx.now,
            rating=rating.value,
            correct=correct,
            confidence=confidence,
            duration_ms=duration_ms,
            context=context,
            first_review=first,
        )
    )
    ctx.session.flush()
    return state


def log_answer(
    ctx: LearningContext,
    item: Item,
    *,
    correct: bool,
    duration_ms: int | None = None,
    context: str = "pretest",
) -> None:
    """Record an answer without touching the schedule (pretest answers are guesses, not retrieval)."""
    ctx.session.add(
        ReviewLog(
            item_id=item.id,
            course_id=item.course_id,
            reviewed_at=ctx.now,
            rating=(Rating.Good if correct else Rating.Again).value,
            correct=correct,
            duration_ms=duration_ms,
            context=context,
            first_review=False,
        )
    )
    ctx.session.flush()


# --------------------------------------------------------------------------- presentation


def present(item: Item, ctx: LearningContext, seed: int | None = None) -> dict[str, Any]:
    """Item payload for the client, without the answer."""
    course = ctx.catalog.course(item.course_id)
    module = course.module(item.module_id) if course else None
    lesson = course.lesson(item.lesson_id) if course and item.lesson_id else None
    payload: dict[str, Any] = {
        "id": item.id,
        "kind": item.kind,
        "course": {"id": item.course_id, "title": course.short_title if course else item.course_id,
                   "color": course.meta.color if course else "#888"},
        "module": module.title if module else None,
        "lesson": {"id": lesson.id, "title": lesson.title} if lesson else None,
    }
    if item.card:
        payload["front_html"] = render_markdown(item.card.front)
        return payload
    question = item.question
    assert question is not None
    payload["type"] = question.type
    payload["prompt_html"] = render_markdown(question.prompt)
    order = list(range(len(question.choices)))
    if question.shuffle and question.type != "truefalse":
        random.Random(seed).shuffle(order)
    payload["choices"] = [{"index": i, "html": render_markdown(question.choices[i].text, inline=True)} for i in order]
    payload["multi"] = question.type == "multi"
    if question.type == "multi":
        payload["pick"] = len(question.correct_indices)
    return payload


def reveal(item: Item) -> dict[str, Any]:
    """The answer side of an item."""
    if item.card:
        return {"back_html": render_markdown(item.card.back)}
    question = item.question
    assert question is not None
    return {
        "solution": question.correct_indices,
        "answers": question.answers,
        "explanation_html": render_markdown(question.explanation),
        "why": {i: render_markdown(c.why, inline=True) for i, c in enumerate(question.choices) if c.why},
    }


# --------------------------------------------------------------------------- queue


@dataclass
class QueueSummary:
    due: int
    new_available: int
    new_left_today: int
    reviewed_today: int

    @property
    def total(self) -> int:
        return self.due + min(self.new_available, self.new_left_today)


def _scope(query, ctx: LearningContext, course_id: str | None, module_id: str | None):
    if course_id:
        query = query.where(ItemState.course_id == course_id)
    if module_id and course_id:
        course = ctx.catalog.course(course_id)
        module = course.module(module_id) if course else None
        ids = module.all_item_ids if module else []
        query = query.where(ItemState.item_id.in_(ids))
    return query


def first_reviews_today(ctx: LearningContext) -> int:
    return int(
        ctx.session.scalar(
            select(func.count()).where(ReviewLog.first_review.is_(True), ReviewLog.reviewed_at >= ctx.day_start_utc())
        )
        or 0
    )


def reviewed_today(ctx: LearningContext) -> int:
    return int(
        ctx.session.scalar(
            select(func.count()).where(ReviewLog.context == "review", ReviewLog.reviewed_at >= ctx.day_start_utc())
        )
        or 0
    )


def _due_states(ctx: LearningContext, course_id: str | None, module_id: str | None) -> list[ItemState]:
    query = select(ItemState).where(ItemState.suspended.is_(False), ItemState.reps > 0, ItemState.due <= ctx.now)
    states = ctx.session.scalars(_scope(query, ctx, course_id, module_id).order_by(ItemState.due)).all()
    return [s for s in states if s.item_id in ctx.catalog.items]


def _new_states(ctx: LearningContext, course_id: str | None, module_id: str | None) -> list[ItemState]:
    query = select(ItemState).where(ItemState.suspended.is_(False), ItemState.reps == 0)
    states = ctx.session.scalars(_scope(query, ctx, course_id, module_id).order_by(ItemState.introduced_at)).all()
    return [s for s in states if s.item_id in ctx.catalog.items]


def queue_summary(ctx: LearningContext, course_id: str | None = None, module_id: str | None = None) -> QueueSummary:
    return QueueSummary(
        due=len(_due_states(ctx, course_id, module_id)),
        new_available=len(_new_states(ctx, course_id, module_id)),
        new_left_today=max(0, ctx.prefs.new_items_per_day - first_reviews_today(ctx)),
        reviewed_today=reviewed_today(ctx),
    )


def next_due(
    ctx: LearningContext,
    *,
    course_id: str | None = None,
    module_id: str | None = None,
    last_item_id: str | None = None,
    position: int = 0,
) -> tuple[Item | None, float | None]:
    """Pick the next item to review. Returns (item, None) or (None, seconds to wait) or (None, None)."""
    due = _due_states(ctx, course_id, module_id)
    new_left = max(0, ctx.prefs.new_items_per_day - first_reviews_today(ctx))
    new = _new_states(ctx, course_id, module_id)[:new_left] if new_left else []

    last = ctx.catalog.item(last_item_id) if last_item_id else None
    due = [s for s in due if s.item_id != last_item_id] or due

    def pick(states: list[ItemState]) -> ItemState:
        if last:
            other = [s for s in states if ctx.catalog.items[s.item_id].module_id != last.module_id]
            if other:
                return other[0]
        return states[0]

    choice: ItemState | None = None
    if new and (not due or position % NEW_ITEM_EVERY == NEW_ITEM_EVERY - 1):
        choice = pick(new)
    elif due:
        choice = pick(due)
    if choice is not None:
        return ctx.catalog.items[choice.item_id], None

    # Nothing due now: wait for items in (re)learning that come back soon (successive relearning).
    query = select(ItemState).where(
        ItemState.suspended.is_(False),
        ItemState.state.in_([State.Learning.value, State.Relearning.value]),
        ItemState.reps > 0,
        ItemState.due <= ctx.now + LEARN_AHEAD,
    )
    soon = ctx.session.scalars(_scope(query, ctx, course_id, module_id).order_by(ItemState.due)).first()
    if soon and soon.item_id in ctx.catalog.items:
        return None, max(1.0, (soon.due - ctx.now).total_seconds())
    return None, None


def next_practice(
    ctx: LearningContext,
    *,
    course_id: str | None,
    module_id: str | None,
    exclude: set[str],
) -> Item | None:
    """Practice mode: weakest introduced items first, regardless of due dates."""
    query = select(ItemState).where(ItemState.suspended.is_(False))
    states = [
        s
        for s in ctx.session.scalars(_scope(query, ctx, course_id, module_id)).all()
        if s.item_id in ctx.catalog.items and s.item_id not in exclude
    ]
    if not states:
        return None
    states.sort(key=lambda s: ctx.srs.retrievability(s, ctx.now))
    return ctx.catalog.items[states[0].item_id]
