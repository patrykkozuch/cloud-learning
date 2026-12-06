"""Statistics for the dashboard and the stats page."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select

from cloudlearn.content.models import Course
from cloudlearn.db import ItemState, ReviewLog, XpEvent
from cloudlearn.learning.context import LearningContext


def heatmap(ctx: LearningContext, weeks: int = 26) -> list[list[dict[str, Any]]]:
    """XP per day as week columns (Monday first), oldest week first."""
    today = ctx.today
    start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
    rows = ctx.session.execute(
        select(XpEvent.day, func.sum(XpEvent.amount)).where(XpEvent.day >= start.isoformat()).group_by(XpEvent.day)
    ).all()
    per_day = {day: int(total) for day, total in rows}
    goal = max(1, ctx.prefs.daily_goal_xp)
    columns: list[list[dict[str, Any]]] = []
    for w in range(weeks):
        column = []
        for d in range(7):
            day = start + timedelta(days=7 * w + d)
            xp = per_day.get(day.isoformat(), 0)
            if xp == 0:
                level = 0
            elif xp < goal / 2:
                level = 1
            elif xp < goal:
                level = 2
            elif xp < goal * 2:
                level = 3
            else:
                level = 4
            column.append({"date": day.isoformat(), "xp": xp, "level": level, "future": day > today})
        columns.append(column)
    return columns


def _local_day(ctx: LearningContext, value) -> date:  # noqa: ANN001
    return value.astimezone(ctx.tz).date()


def reviews_per_day(ctx: LearningContext, days: int = 30) -> list[dict[str, Any]]:
    since = ctx.day_start_utc(ctx.today - timedelta(days=days - 1))
    logs = ctx.session.execute(
        select(ReviewLog.reviewed_at, ReviewLog.correct, ReviewLog.rating).where(
            ReviewLog.reviewed_at >= since, ReviewLog.context != "pretest"
        )
    ).all()
    counts: dict[date, list[int]] = defaultdict(lambda: [0, 0])
    for reviewed_at, correct, rating in logs:
        bucket = counts[_local_day(ctx, reviewed_at)]
        bucket[0] += 1
        ok = correct if correct is not None else rating > 1
        bucket[1] += int(bool(ok))
    result = []
    for i in range(days):
        day = ctx.today - timedelta(days=days - 1 - i)
        total, ok = counts.get(day, [0, 0])
        result.append({"date": day.isoformat(), "total": total, "correct": ok})
    return result


def calibration(ctx: LearningContext) -> dict[str, Any]:
    rows = ctx.session.execute(
        select(ReviewLog.confidence, func.count(), func.coalesce(func.sum(ReviewLog.correct), 0))
        .where(ReviewLog.confidence.is_not(None), ReviewLog.correct.is_not(None))
        .group_by(ReviewLog.confidence)
    ).all()
    data = {conf: {"total": int(total), "correct": int(correct)} for conf, total, correct in rows}
    for key in ("sure", "unsure"):
        data.setdefault(key, {"total": 0, "correct": 0})
        bucket = data[key]
        bucket["accuracy"] = round(100 * bucket["correct"] / bucket["total"]) if bucket["total"] else None
    data["confident_errors"] = data["sure"]["total"] - data["sure"]["correct"]
    return data


def forecast(ctx: LearningContext, days: int = 14) -> list[dict[str, Any]]:
    horizon = ctx.day_start_utc(ctx.today + timedelta(days=days))
    dues = ctx.session.scalars(
        select(ItemState.due).where(ItemState.suspended.is_(False), ItemState.reps > 0, ItemState.due < horizon)
    ).all()
    counts: dict[date, int] = defaultdict(int)
    for due in dues:
        counts[max(ctx.today, _local_day(ctx, due))] += 1
    return [
        {"date": (ctx.today + timedelta(days=i)).isoformat(), "count": counts.get(ctx.today + timedelta(days=i), 0)}
        for i in range(days)
    ]


def retention(ctx: LearningContext, days: int = 30) -> int | None:
    """Share of successful recalls in scheduled reviews over the last ``days`` days."""
    series = reviews_per_day(ctx, days)
    total = sum(d["total"] for d in series)
    return round(100 * sum(d["correct"] for d in series) / total) if total else None


def mastery(ctx: LearningContext, course: Course) -> dict[str, Any]:
    """Estimated probability of recalling each item right now (0 for items not yet learned).

    ``mastery`` averages over *all* items (so it reflects coverage and retention together);
    ``coverage`` is the share of items you have started.
    """
    states = {
        s.item_id: s
        for s in ctx.session.scalars(select(ItemState).where(ItemState.course_id == course.id)).all()
    }

    def summarise(item_ids: list[str]) -> dict[str, Any]:
        if not item_ids:
            return {"items": 0, "mastery": None, "coverage": None}
        recall = [ctx.srs.retrievability(states[i], ctx.now) if i in states else 0.0 for i in item_ids]
        started = sum(1 for i in item_ids if i in states and (states[i].reps or 0) > 0)
        return {
            "items": len(item_ids),
            "mastery": round(100 * sum(recall) / len(item_ids)),
            "coverage": round(100 * started / len(item_ids)),
        }

    all_ids = list(course.items)
    domains = []
    for domain in course.meta.domains:
        ids = [i for i, item in course.items.items() if item.domain == domain.id]
        domains.append({"id": domain.id, "title": domain.title, "weight": domain.weight, **summarise(ids)})
    modules = [{"id": m.id, "title": m.title, **summarise(m.all_item_ids)} for m in course.modules]
    return {"overall": summarise(all_ids), "domains": domains, "modules": modules}


def totals(ctx: LearningContext) -> dict[str, int]:
    session = ctx.session
    return {
        "items_learning": session.scalar(select(func.count()).where(ItemState.reps > 0)) or 0,
        "reviews": session.scalar(select(func.count()).where(ReviewLog.context == "review")) or 0,
        "answers": session.scalar(select(func.count(ReviewLog.id))) or 0,
        "minutes": round((session.scalar(select(func.coalesce(func.sum(ReviewLog.duration_ms), 0))) or 0) / 60000),
    }
