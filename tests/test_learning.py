from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

from fsrs import Rating

from cloudlearn.db import ItemState
from cloudlearn.learning import gamification as g
from cloudlearn.learning.exam import allocate, build_exam, save_answer, start_exam, submit_exam
from cloudlearn.learning.progress import complete_lesson, course_progress
from cloudlearn.learning.review import grade, next_due, queue_summary, record_review
from cloudlearn.learning.srs import humanize_interval, rating_from_answer


def test_levels():
    assert g.level_threshold(1) == 0
    assert g.level_threshold(2) == 100
    assert g.level_threshold(3) == 250
    info = g.level_info(260)
    assert info.level == 3 and info.xp_into_level == 10 and info.xp_for_next == 200
    assert g.level_info(0).title == "Newcomer"


def test_streak_with_freezes(make_ctx):
    ctx = make_ctx()
    day = date(2026, 1, 1)
    for i in range(7):
        streak, _ = g.register_activity(ctx.session, day + timedelta(days=i))
    assert streak.current == 7 and streak.freezes == 1
    # Miss one day: the freeze covers it.
    streak, comeback = g.register_activity(ctx.session, day + timedelta(days=8))
    assert streak.current == 8 and streak.freezes == 0 and not comeback
    # Miss two days without freezes: streak restarts.
    streak, _ = g.register_activity(ctx.session, day + timedelta(days=11))
    assert streak.current == 1 and streak.longest == 8
    # A long break is a comeback.
    _, comeback = g.register_activity(ctx.session, day + timedelta(days=30))
    assert comeback


def test_streak_display_today_and_at_risk():
    s = g.Streak(current=5, longest=5, last_active="2026-01-10", freezes=0)
    assert s.display(date(2026, 1, 10))["active_today"]
    risky = s.display(date(2026, 1, 11))
    assert risky["current"] == 5 and risky["at_risk"]
    assert s.display(date(2026, 1, 13))["current"] == 0


def test_rating_from_answer():
    assert rating_from_answer(False, "sure") == Rating.Again
    assert rating_from_answer(True, "unsure") == Rating.Hard
    assert rating_from_answer(True, "sure") == Rating.Good
    assert humanize_interval(timedelta(minutes=10)) == "10m"
    assert humanize_interval(timedelta(days=3)) == "3d"


def test_grading(catalog):
    item = catalog.items["test:pre-1"]
    assert grade(item, [1])
    assert not grade(item, [0])
    assert not grade(item, [0, 1])


def test_lesson_completion_introduces_items_and_rewards(make_ctx, catalog):
    ctx = make_ctx()
    course = catalog.courses["test"]
    lesson = course.lessons[0]
    newly, added = complete_lesson(ctx, course, lesson)
    # Lesson items (2) + module bank (15), because this completes the module.
    assert newly and added == 17
    assert course_progress(ctx.session, course)["lessons_done"] == 1
    rewarder = ctx.rewarder()
    rewarder.add("lesson_complete", ref=lesson.id, course_id=course.id)
    reward = rewarder.finish()
    assert reward["xp"] >= 20
    assert any(a["key"] == "first-lesson" for a in reward["achievements"])
    assert reward["streak"] == 1


def test_queue_respects_new_limit_and_relearning(make_ctx, catalog):
    now = datetime(2026, 3, 1, 12, tzinfo=UTC)
    ctx = make_ctx(now)
    ctx.prefs.new_items_per_day = 3
    course = catalog.courses["test"]
    complete_lesson(ctx, course, course.lessons[0])
    summary = queue_summary(ctx)
    assert summary.new_available == 17 and summary.new_left_today == 3 and summary.total == 3

    seen = []
    for position in range(3):
        item, wait = next_due(ctx, last_item_id=seen[-1] if seen else None, position=position)
        assert item is not None and wait is None
        record_review(ctx, item, Rating.Again if position == 0 else Rating.Good, correct=position != 0)
        seen.append(item.id)
    assert len(set(seen)) == 3
    # New-item budget is used up; the failed item comes back after a short wait.
    item, wait = next_due(ctx, last_item_id=seen[-1], position=3)
    assert item is None and wait is not None and wait <= 600
    ctx.session.commit()
    later = make_ctx(now + timedelta(minutes=11))
    later.prefs.new_items_per_day = 3
    item, _ = next_due(later, position=4)
    assert item is not None and item.id in seen


def test_review_updates_fsrs_state(make_ctx, catalog):
    ctx = make_ctx()
    item = catalog.items["test:a-1"]
    state = record_review(ctx, item, Rating.Good, correct=True, confidence="sure")
    assert state.reps == 1 and state.due > ctx.now
    assert isinstance(ctx.session.get(ItemState, item.id).due, datetime)


def test_exam_allocation():
    assert allocate({"a": 70, "b": 30}, {"a": 100, "b": 100}, 10) == {"a": 7, "b": 3}
    # Not enough beta questions: the rest goes to alpha.
    assert allocate({"a": 70, "b": 30}, {"a": 100, "b": 1}, 10) == {"a": 9, "b": 1}
    assert sum(allocate({"a": 1, "b": 1, "c": 1}, {"a": 5, "b": 5, "c": 5}, 10).values()) == 10
    assert allocate({"a": 1}, {"a": 3}, 10) == {"a": 3}


def test_exam_flow(make_ctx, catalog):
    ctx = make_ctx()
    course = catalog.courses["test"]
    items = build_exam(course, random.Random(1))
    assert len(items) == 10
    domains = [i.domain for i in items]
    assert domains.count("beta") == 3
    attempt = start_exam(ctx, course, seed=2)
    for item_id in attempt.question_ids[:5]:
        item = catalog.items[item_id]
        save_answer(attempt, item_id, item.question.correct_indices, flagged=False)
    results = submit_exam(ctx, attempt, course)
    assert attempt.correct == 5 and attempt.score == 50.0 and attempt.passed is False
    assert sum(r["total"] for r in results.values()) == 10
    assert ctx.session.get(ItemState, attempt.question_ids[0]).reps == 1
