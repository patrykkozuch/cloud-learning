"""Timed practice exams sampled by domain weight. Feedback is shown only at the end."""

from __future__ import annotations

import math
import random
from datetime import timedelta
from typing import Any

from fsrs import Rating

from cloudlearn.content.models import Course, ExamConfig, Item
from cloudlearn.db import ExamAttempt
from cloudlearn.learning.context import LearningContext
from cloudlearn.learning.review import grade, record_review


def allocate(weights: dict[str, float], available: dict[str, int], total: int) -> dict[str, int]:
    """Split ``total`` questions across domains by weight (largest remainder), capped by availability."""
    counts = dict.fromkeys(weights, 0)
    remaining = min(total, sum(available.values()))
    active = {d for d in weights if available.get(d, 0) > 0 and weights[d] > 0}
    while remaining > 0 and active:
        weight_sum = sum(weights[d] for d in active)
        quotas = {d: remaining * weights[d] / weight_sum for d in active}
        grant = {d: min(int(quotas[d]), available[d] - counts[d]) for d in active}
        if sum(grant.values()) == 0:
            # Hand out single questions by largest remainder.
            for d in sorted(active, key=lambda d: quotas[d] - int(quotas[d]), reverse=True):
                if remaining == 0:
                    break
                if counts[d] < available[d]:
                    counts[d] += 1
                    remaining -= 1
        else:
            for d, n in grant.items():
                counts[d] += n
                remaining -= n
        active = {d for d in active if counts[d] < available[d]}
    return counts


def time_limit(exam: ExamConfig, count: int) -> int:
    """Minutes for an exam of ``count`` questions: shorter banks keep the same pace per question."""
    if count >= exam.questions:
        return exam.time_limit_minutes
    return max(1, math.ceil(exam.time_limit_minutes * count / exam.questions))


def build_exam(course: Course, rng: random.Random) -> list[Item]:
    exam = course.meta.exam
    assert exam is not None
    pool = [item for item in course.items.values() if item.exam_eligible]
    weights = {d.id: d.weight for d in course.meta.domains}
    by_domain: dict[str, list[Item]] = {}
    for item in pool:
        key = item.domain if item.domain in weights else ""
        by_domain.setdefault(key, []).append(item)
    if not weights or "" in by_domain:
        weights.setdefault("", min(weights.values()) if weights else 1.0)
    counts = allocate(weights, {d: len(items) for d, items in by_domain.items()}, exam.questions)
    chosen: list[Item] = []
    for domain, n in counts.items():
        chosen += rng.sample(by_domain.get(domain, []), n)
    rng.shuffle(chosen)  # interleave domains
    return chosen


def start_exam(ctx: LearningContext, course: Course, seed: int | None = None) -> ExamAttempt:
    exam = course.meta.exam
    assert exam is not None
    rng = random.Random(seed)
    items = build_exam(course, rng)
    answers: dict[str, Any] = {}
    for item in items:
        assert item.question is not None
        order = list(range(len(item.question.choices)))
        if item.question.shuffle and item.question.type != "truefalse":
            rng.shuffle(order)
        answers[item.id] = {"order": order, "answer": [], "flagged": False}
    attempt = ExamAttempt(
        course_id=course.id,
        started_at=ctx.now,
        deadline=ctx.now + timedelta(minutes=time_limit(exam, len(items))),
        question_ids=[i.id for i in items],
        answers=answers,
        passing_score=exam.passing_score,
    )
    ctx.session.add(attempt)
    ctx.session.flush()
    return attempt


def save_answer(attempt: ExamAttempt, item_id: str, answer: list[int], flagged: bool) -> None:
    if item_id not in attempt.answers:
        raise KeyError(item_id)
    entry = dict(attempt.answers[item_id])
    entry["answer"] = sorted({int(a) for a in answer})
    entry["flagged"] = bool(flagged)
    attempt.answers = {**attempt.answers, item_id: entry}


def submit_exam(ctx: LearningContext, attempt: ExamAttempt, course: Course) -> dict[str, Any]:
    """Score the attempt and feed every answer into the FSRS schedule."""
    if attempt.submitted_at is not None:
        return attempt.domain_results or {}
    correct = 0
    domains: dict[str, dict[str, Any]] = {}
    for item_id in attempt.question_ids:
        item = ctx.catalog.item(item_id)
        if item is None:
            continue
        entry = attempt.answers.get(item_id, {})
        is_correct = bool(entry.get("answer")) and grade(item, entry.get("answer"))
        correct += is_correct
        key = item.domain or ""
        bucket = domains.setdefault(key, {"correct": 0, "total": 0})
        bucket["total"] += 1
        bucket["correct"] += int(is_correct)
        # Flagged-but-correct counts as an unsure answer.
        rating = Rating.Again if not is_correct else (Rating.Hard if entry.get("flagged") else Rating.Good)
        record_review(
            ctx,
            item,
            rating,
            correct=is_correct,
            confidence="unsure" if entry.get("flagged") else None,
            context="exam",
        )
    total = len(attempt.question_ids)
    attempt.correct = correct
    attempt.score = round(100 * correct / total, 1) if total else 0.0
    attempt.passed = attempt.score >= attempt.passing_score
    attempt.submitted_at = min(ctx.now, attempt.deadline + timedelta(minutes=1))
    for key, bucket in domains.items():
        domain = course.domain(key)
        bucket["title"] = domain.title if domain else "Other"
    attempt.domain_results = domains
    return domains
