"""Course-specific checks for the AWS Certified Solutions Architect – Associate course.

The shared tests prove that every shipped course loads and renders. These tests hold the SAA
course to the exam's format and to the learning design its lessons and labs follow.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cloudlearn.content.loader import load_catalog
from cloudlearn.content.models import Course
from cloudlearn.learning.exam import allocate

SHIPPED = Path(__file__).resolve().parent.parent / "courses"
CHOOSE = {"TWO": 2, "THREE": 3, "FOUR": 4}


@pytest.fixture(scope="module")
def course() -> Course:
    catalog = load_catalog([SHIPPED])
    assert "aws-saa" in catalog.courses, [str(error) for error in catalog.errors]
    return catalog.courses["aws-saa"]


def exam_questions(course: Course):
    return [item for item in course.items.values() if item.exam_eligible and item.question]


def test_domains_and_exam_follow_the_exam_guide(course: Course):
    assert {d.id: d.weight for d in course.meta.domains} == {
        "secure": 30,
        "resilient": 26,
        "performant": 24,
        "cost": 20,
    }
    exam = course.meta.exam
    assert exam is not None
    assert (exam.questions, exam.time_limit_minutes, exam.passing_score) == (65, 130, 72)


def test_every_domain_has_enough_questions_for_fresh_practice_exams(course: Course):
    available: dict[str, int] = {}
    for item in exam_questions(course):
        assert item.domain, f"{item.id} has no domain"
        available[item.domain] = available.get(item.domain, 0) + 1
    weights = {d.id: d.weight for d in course.meta.domains}
    quotas = allocate(weights, available, course.meta.exam.questions)
    assert sum(quotas.values()) == course.meta.exam.questions
    for domain, quota in quotas.items():
        # Five exams in a row should be able to draw new questions in every domain.
        assert available[domain] >= 5 * quota, f"{domain}: {available[domain]} questions for {quota} per exam"


def test_exam_questions_use_the_exam_formats(course: Course):
    problems = []
    for item in exam_questions(course):
        question = item.question
        correct = sum(choice.correct for choice in question.choices)
        if question.type == "single":
            if correct != 1 or len(question.choices) < 4:
                problems.append(f"{item.id}: single choice needs 4+ options and exactly one correct")
        elif question.type == "multi":
            match = re.search(r"\(Choose (TWO|THREE|FOUR)\.\)", question.prompt)
            if not match or CHOOSE[match.group(1)] != correct or len(question.choices) < 5:
                problems.append(f"{item.id}: multiple response needs 5+ options and '(Choose N.)' matching the answers")
        else:
            problems.append(f"{item.id}: {question.type} questions don't appear on the exam; set exam: false")
    assert not problems, "\n".join(problems)


def test_answers_are_explained(course: Course):
    problems = []
    for item in exam_questions(course):
        question = item.question
        if not question.explanation.strip():
            problems.append(f"{item.id}: no explanation")
        for choice in question.choices:
            if not choice.correct and not choice.why.strip():
                problems.append(f"{item.id}: wrong option without a why: {choice.text[:50]}")
    assert not problems, "\n".join(problems)


def test_modules_cover_the_course_and_each_has_a_bank(course: Course):
    assert len(course.modules) == 21
    domains = {d.id for d in course.meta.domains}
    for module in course.modules:
        assert module.meta.domain in domains, f"{module.id}: domain {module.meta.domain!r}"
        assert len(module.meta.objectives) >= 3, f"{module.id}: needs objectives"
        assert len(module.bank_item_ids) >= 15, f"{module.id}: only {len(module.bank_item_ids)} bank items"


def test_lessons_follow_the_learning_design(course: Course):
    problems = []
    for lesson in course.lessons:
        meta = lesson.meta
        questions = [i for i in lesson.item_ids if course.items[i].kind == "question"]
        if not meta.minutes or len(meta.objectives) < 2 or len(meta.key_points) < 3:
            problems.append(f"{lesson.id}: needs minutes, 2+ objectives and 3+ key points")
        if len(meta.pretest) < 2:
            problems.append(f"{lesson.id}: needs a warm-up of 2+ questions")
        if not questions:
            problems.append(f"{lesson.id}: needs at least one inline question")
        if not lesson.reflect_ids:
            problems.append(f"{lesson.id}: needs a free-recall reflect block")
    assert not problems, "\n".join(problems)


def test_every_lab_is_linked_from_a_lesson(course: Course):
    linked = {lab_id for lesson in course.lessons for lab_id in lesson.meta.labs}
    assert linked == {lab.id for lab in course.labs}


def test_labs_are_complete(course: Course):
    problems = []
    for lab in course.labs:
        meta = lab.meta
        if not (meta.summary and meta.minutes and meta.domain and meta.modules and len(meta.objectives) >= 2):
            problems.append(f"{lab.id}: needs a summary, minutes, domain, modules and 2+ objectives")
        if len(meta.checks) < 2:
            problems.append(f"{lab.id}: needs at least two checks")
        if any(lab.starter_dir.glob("*.tf")) and meta.checks[0].run != "terraform validate -no-color":
            problems.append(f"{lab.id}: a Terraform lab's first check validates the configuration")
        if "**Explore:**" not in lab.readme:
            problems.append(f"{lab.id}: README needs an **Explore:** section")
    assert not problems, "\n".join(problems)
