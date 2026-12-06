"""Learner preferences, stored in the database."""

from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from cloudlearn.db import KeyValue

KEY = "preferences"


class Preferences(BaseModel):
    daily_goal_xp: int = Field(50, ge=10, le=1000)
    new_items_per_day: int = Field(20, ge=0, le=500)
    # FSRS target probability of recall when an item comes due.
    desired_retention: float = Field(0.90, ge=0.70, le=0.97)
    # Optional lesson steps (each is backed by research, but you can switch them off).
    pretest_enabled: bool = True
    recall_enabled: bool = True
    confidence_enabled: bool = True
    # Ask for the answer to be typed before revealing a flashcard (generation effect).
    type_card_answers: bool = False
    # IANA time zone for "today" and streaks; empty = server setting (CLOUDLEARN_TIMEZONE / $TZ).
    timezone: str = ""


def load_preferences(session: Session) -> Preferences:
    row = session.get(KeyValue, KEY)
    if row is None or not isinstance(row.value, dict):
        return Preferences()
    return Preferences.model_validate({**Preferences().model_dump(), **row.value})


def save_preferences(session: Session, prefs: Preferences) -> None:
    row = session.get(KeyValue, KEY)
    if row is None:
        session.add(KeyValue(key=KEY, value=prefs.model_dump()))
    else:
        row.value = prefs.model_dump()
