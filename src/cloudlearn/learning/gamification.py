"""Light gamification: XP, levels, a forgiving streak, a daily goal and achievements.

Design rules (see docs/learning-science.md, section 11):
- XP rewards effortful learning actions, never only correctness, so self-grading stays honest.
- Feedback is informational; nothing is locked behind XP; there are no penalties.
- Streaks earn freezes that cover missed days automatically.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from cloudlearn.content.loader import Catalog
from cloudlearn.db import (
    Achievement,
    ExamAttempt,
    KeyValue,
    LabProgress,
    LessonProgress,
    Note,
    ReviewLog,
    XpEvent,
)

XP: dict[str, int] = {
    "review": 2,
    "lesson_question": 2,
    "pretest": 1,
    "posttest": 1,
    "reflection": 5,
    "recall": 10,
    "lesson_complete": 20,
    "exam_complete": 30,
    "exam_passed": 50,
    "achievement": 25,
    "daily_goal": 10,
}
LAB_XP = {"beginner": 50, "intermediate": 75, "advanced": 100}
UNASSISTED_BONUS = 25
MAX_FREEZES = 2
FREEZE_EVERY_DAYS = 7

LEVEL_TITLES: list[tuple[int, str]] = [
    (1, "Newcomer"),
    (3, "Apprentice"),
    (5, "Practitioner"),
    (8, "Builder"),
    (12, "Engineer"),
    (16, "Senior Engineer"),
    (21, "Architect"),
    (27, "Principal"),
    (34, "Distinguished"),
]


# --------------------------------------------------------------------------- levels


def level_threshold(level: int) -> int:
    """Total XP needed to reach ``level`` (level 1 starts at 0 XP)."""
    n = level - 1
    return 100 * n + 25 * n * (n - 1)


@dataclass
class LevelInfo:
    level: int
    title: str
    xp_into_level: int
    xp_for_next: int

    @property
    def progress(self) -> float:
        return self.xp_into_level / self.xp_for_next if self.xp_for_next else 1.0


def level_info(total_xp: int) -> LevelInfo:
    level = 1
    while total_xp >= level_threshold(level + 1):
        level += 1
    title = next(t for lvl, t in reversed(LEVEL_TITLES) if level >= lvl)
    start = level_threshold(level)
    return LevelInfo(level, title, total_xp - start, level_threshold(level + 1) - start)


def total_xp(session: Session) -> int:
    return int(session.scalar(select(func.coalesce(func.sum(XpEvent.amount), 0))) or 0)


def xp_on_day(session: Session, day: date) -> int:
    return int(
        session.scalar(select(func.coalesce(func.sum(XpEvent.amount), 0)).where(XpEvent.day == day.isoformat()))
        or 0
    )


# --------------------------------------------------------------------------- streak

STREAK_KEY = "streak"


@dataclass
class Streak:
    current: int = 0
    longest: int = 0
    last_active: str | None = None
    freezes: int = 0
    frozen_days: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, session: Session) -> Streak:
        row = session.get(KeyValue, STREAK_KEY)
        if row is None or not isinstance(row.value, dict):
            return cls()
        return cls(**{k: v for k, v in row.value.items() if k in cls.__dataclass_fields__})

    def save(self, session: Session) -> None:
        value = {
            "current": self.current,
            "longest": self.longest,
            "last_active": self.last_active,
            "freezes": self.freezes,
            "frozen_days": self.frozen_days[-60:],
        }
        row = session.get(KeyValue, STREAK_KEY)
        if row is None:
            session.add(KeyValue(key=STREAK_KEY, value=value))
        else:
            row.value = value

    def missed_days(self, today: date) -> int:
        if not self.last_active:
            return 0
        return max(0, (today - date.fromisoformat(self.last_active)).days - 1)

    def display(self, today: date) -> dict[str, Any]:
        """Streak as it should be shown today (before any activity today)."""
        active_today = self.last_active == today.isoformat()
        missed = self.missed_days(today)
        alive = self.last_active is not None and (missed == 0 or missed <= self.freezes)
        current = self.current if (active_today or alive) else 0
        return {
            "current": current,
            "longest": self.longest,
            "freezes": self.freezes,
            "active_today": active_today,
            "at_risk": current > 0 and not active_today,
            "will_use_freezes": 0 if active_today else missed if alive else 0,
        }


def register_activity(session: Session, today: date) -> tuple[Streak, bool]:
    """Count today as an active day. Returns the streak and whether this is a comeback (7+ days away)."""
    streak = Streak.load(session)
    today_s = today.isoformat()
    if streak.last_active == today_s:
        return streak, False
    comeback = False
    if streak.last_active is None:
        streak.current = 1
    else:
        missed = streak.missed_days(today)
        comeback = missed >= 7
        if missed == 0:
            streak.current += 1
        elif missed <= streak.freezes:
            streak.freezes -= missed
            last = date.fromisoformat(streak.last_active)
            streak.frozen_days += [(last + timedelta(days=i + 1)).isoformat() for i in range(missed)]
            streak.current += 1
        else:
            streak.current = 1
    streak.last_active = today_s
    if streak.current % FREEZE_EVERY_DAYS == 0:
        streak.freezes = min(MAX_FREEZES, streak.freezes + 1)
    streak.longest = max(streak.longest, streak.current)
    streak.save(session)
    return streak, comeback


# --------------------------------------------------------------------------- achievements


@dataclass(frozen=True)
class AchievementDef:
    key: str
    title: str
    description: str
    icon: str
    check: Callable[[dict[str, Any]], bool]


ACHIEVEMENTS: list[AchievementDef] = [
    AchievementDef("first-lesson", "First steps", "Complete your first lesson.", "🚀", lambda s: s["lessons"] >= 1),
    AchievementDef("first-lab", "Hello, cloud", "Complete your first hands-on lab.", "🧪", lambda s: s["labs"] >= 1),
    AchievementDef("labs-5", "Infrastructure as code", "Complete 5 labs.", "🏗️", lambda s: s["labs"] >= 5),
    AchievementDef(
        "unassisted", "No hints needed", "Finish a lab without hints or the solution.", "🥷",
        lambda s: s["unassisted_labs"] >= 1,
    ),
    AchievementDef("reviews-50", "Recall rookie", "Complete 50 reviews.", "🧠", lambda s: s["reviews"] >= 50),
    AchievementDef("reviews-500", "Memory machine", "Complete 500 reviews.", "🧬", lambda s: s["reviews"] >= 500),
    AchievementDef("streak-7", "On fire", "Reach a 7-day streak.", "🔥", lambda s: s["longest_streak"] >= 7),
    AchievementDef("streak-30", "Unstoppable", "Reach a 30-day streak.", "☄️", lambda s: s["longest_streak"] >= 30),
    AchievementDef(
        "self-explainer", "Self-explainer", "Write 10 explanations in your own words.", "✍️",
        lambda s: s["reflections"] >= 10,
    ),
    AchievementDef(
        "calibrated", "Well calibrated", "Be right at least 85% of the time over 50+ answers marked “I'm sure”.",
        "🎯", lambda s: s["sure_total"] >= 50 and s["sure_correct"] / s["sure_total"] >= 0.85,
    ),
    AchievementDef(
        "error-hunter", "Error hunter", "Fix 10 confident mistakes on a later review.", "🔍",
        lambda s: s["corrected_confident"] >= 10,
    ),
    AchievementDef(
        "growth", "Growth mindset", "Score higher on a lesson's warm-up questions at the end than at the start.",
        "📈", lambda s: s["pretest_gains"] >= 1,
    ),
    AchievementDef("exam-passed", "Exam ready", "Pass a practice exam.", "🏆", lambda s: s["exams_passed"] >= 1),
    AchievementDef(
        "course-complete", "Course complete", "Finish every lesson in a course.", "🎓",
        lambda s: s["courses_completed"] >= 1,
    ),
    AchievementDef("comeback", "Welcome back", "Return after a break of a week or more.", "👋", lambda s: s["comeback"]),
]
ACHIEVEMENTS_BY_KEY = {a.key: a for a in ACHIEVEMENTS}


def achievement_stats(session: Session, catalog: Catalog, comeback: bool = False) -> dict[str, Any]:
    completed_lessons = session.execute(
        select(LessonProgress.course_id, LessonProgress.lesson_id).where(LessonProgress.completed_at.is_not(None))
    ).all()
    done = {(c, le) for c, le in completed_lessons}
    courses_completed = sum(
        1
        for course in catalog.courses.values()
        if course.lessons and all((course.id, lesson.id) in done for lesson in course.lessons)
    )
    corrected = session.execute(
        text(
            "SELECT COUNT(DISTINCT a.item_id) FROM review_logs a JOIN review_logs b "
            "ON a.item_id = b.item_id AND b.reviewed_at > a.reviewed_at AND b.correct = 1 "
            "WHERE a.confidence = 'sure' AND a.correct = 0"
        )
    ).scalar()
    sure = session.execute(
        select(func.count(), func.coalesce(func.sum(ReviewLog.correct), 0)).where(
            ReviewLog.confidence == "sure", ReviewLog.correct.is_not(None)
        )
    ).one()
    return {
        "lessons": len(done),
        "labs": session.scalar(select(func.count()).where(LabProgress.completed_at.is_not(None))) or 0,
        "unassisted_labs": session.scalar(
            select(func.count()).where(
                LabProgress.completed_at.is_not(None),
                LabProgress.hints_revealed == 0,
                LabProgress.solution_viewed.is_(False),
            )
        )
        or 0,
        "reviews": session.scalar(select(func.count()).where(ReviewLog.context == "review")) or 0,
        "reflections": session.scalar(select(func.count()).where(Note.kind == "reflection")) or 0,
        "sure_total": int(sure[0] or 0),
        "sure_correct": int(sure[1] or 0),
        "corrected_confident": int(corrected or 0),
        "pretest_gains": session.scalar(
            select(func.count()).where(
                LessonProgress.posttest_correct.is_not(None),
                LessonProgress.pretest_correct.is_not(None),
                LessonProgress.posttest_correct > LessonProgress.pretest_correct,
            )
        )
        or 0,
        "exams_passed": session.scalar(select(func.count()).where(ExamAttempt.passed.is_(True))) or 0,
        "longest_streak": Streak.load(session).longest,
        "courses_completed": courses_completed,
        "comeback": comeback,
    }


def unlocked_keys(session: Session) -> set[str]:
    return set(session.scalars(select(Achievement.key)))


# --------------------------------------------------------------------------- rewards


@dataclass
class Rewarder:
    """Collects XP for one user action, then updates streak, achievements and the daily goal."""

    session: Session
    catalog: Catalog
    now: datetime
    today: date
    daily_goal: int
    _events: list[tuple[str, int, str | None, str | None]] = field(default_factory=list)

    def add(self, kind: str, amount: int | None = None, ref: str | None = None, course_id: str | None = None) -> None:
        value = XP.get(kind, 0) if amount is None else amount
        if value > 0:
            self._events.append((kind, value, ref, course_id))

    def _insert(self, kind: str, amount: int, ref: str | None, course_id: str | None) -> None:
        self.session.add(
            XpEvent(at=self.now, day=self.today.isoformat(), amount=amount, kind=kind, ref=ref, course_id=course_id)
        )

    def finish(self) -> dict[str, Any] | None:
        if not self._events:
            return None
        before_total = total_xp(self.session)
        before_daily = xp_on_day(self.session, self.today)
        for event in self._events:
            self._insert(*event)
        self.session.flush()

        streak, comeback = register_activity(self.session, self.today)
        unlocked: list[AchievementDef] = []
        have = unlocked_keys(self.session)
        if len(have) < len(ACHIEVEMENTS):
            stats = achievement_stats(self.session, self.catalog, comeback=comeback)
            for achievement in ACHIEVEMENTS:
                if achievement.key not in have and achievement.check(stats):
                    self.session.add(Achievement(key=achievement.key, unlocked_at=self.now))
                    self._insert("achievement", XP["achievement"], achievement.key, None)
                    unlocked.append(achievement)

        gained_so_far = sum(e[1] for e in self._events)
        goal_reached = before_daily < self.daily_goal <= before_daily + gained_so_far
        if goal_reached:
            self._insert("daily_goal", XP["daily_goal"], self.today.isoformat(), None)
        self.session.flush()

        after_total = total_xp(self.session)
        before_level = level_info(before_total)
        after_level = level_info(after_total)
        return {
            "xp": after_total - before_total,
            "total_xp": after_total,
            "level": after_level.level,
            "level_title": after_level.title,
            "level_up": after_level.level > before_level.level,
            "level_progress": round(after_level.progress, 4),
            "streak": streak.current,
            "daily_xp": xp_on_day(self.session, self.today),
            "daily_goal": self.daily_goal,
            "goal_reached": goal_reached,
            "achievements": [
                {"key": a.key, "title": a.title, "icon": a.icon, "description": a.description} for a in unlocked
            ],
        }
