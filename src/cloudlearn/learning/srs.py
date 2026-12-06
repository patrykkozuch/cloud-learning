"""Spaced repetition with FSRS (via the ``fsrs`` package)."""

from __future__ import annotations

from datetime import datetime, timedelta

from fsrs import Card, Rating, Scheduler, State

from cloudlearn.db import ItemState

RATING_NAMES = {Rating.Again: "Again", Rating.Hard: "Hard", Rating.Good: "Good", Rating.Easy: "Easy"}


def rating_from_answer(correct: bool, confidence: str | None) -> Rating:
    """Turn an auto-graded answer into an FSRS rating.

    Wrong -> Again. Right but unsure -> Hard (a lucky guess should come back sooner).
    Right and sure -> Good. "Easy" is reserved for self-rated flashcards.
    """
    if not correct:
        return Rating.Again
    if confidence == "unsure":
        return Rating.Hard
    return Rating.Good


def humanize_interval(delta: timedelta) -> str:
    seconds = max(0, int(delta.total_seconds()))
    if seconds < 60:
        return "<1m"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    days = round(seconds / 86400)
    if days < 31:
        return f"{days}d"
    if days < 365:
        return f"{days / 30.4:.1f}mo".replace(".0mo", "mo")
    return f"{days / 365:.1f}y".replace(".0y", "y")


class SRS:
    def __init__(self, desired_retention: float = 0.9):
        self.scheduler = Scheduler(desired_retention=desired_retention)
        self._preview = Scheduler(desired_retention=desired_retention, enable_fuzzing=False)

    @staticmethod
    def new_state(item_id: str, course_id: str, now: datetime) -> ItemState:
        return ItemState(
            item_id=item_id,
            course_id=course_id,
            state=State.Learning.value,
            step=0,
            stability=None,
            difficulty=None,
            due=now,
            last_review=None,
            reps=0,
            lapses=0,
            introduced_at=now,
            suspended=False,
        )

    @staticmethod
    def to_card(st: ItemState) -> Card:
        return Card(
            state=State(st.state),
            step=st.step,
            stability=st.stability,
            difficulty=st.difficulty,
            due=st.due,
            last_review=st.last_review,
        )

    def review(self, st: ItemState, rating: Rating, now: datetime) -> None:
        """Apply a review to ``st`` in place."""
        before = State(st.state)
        card, _log = self.scheduler.review_card(self.to_card(st), rating, now)
        st.state = card.state.value
        st.step = card.step
        st.stability = card.stability
        st.difficulty = card.difficulty
        st.due = card.due
        st.last_review = card.last_review
        st.reps = (st.reps or 0) + 1
        if rating == Rating.Again and before == State.Review:
            st.lapses = (st.lapses or 0) + 1

    def preview(self, st: ItemState, now: datetime) -> dict[int, str]:
        """Next interval for each rating, for showing on the rating buttons."""
        card = self.to_card(st)
        return {
            rating.value: humanize_interval(self._preview.review_card(card, rating, now)[0].due - now)
            for rating in (Rating.Again, Rating.Hard, Rating.Good, Rating.Easy)
        }

    def retrievability(self, st: ItemState, now: datetime) -> float:
        if st.last_review is None or st.stability is None:
            return 0.0
        return float(self.scheduler.get_card_retrievability(self.to_card(st), now))
