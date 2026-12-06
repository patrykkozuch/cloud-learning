"""Bundle of per-request state used by the learning logic."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from cloudlearn.content.loader import Catalog
from cloudlearn.learning.gamification import Rewarder
from cloudlearn.learning.prefs import Preferences, load_preferences
from cloudlearn.learning.srs import SRS


@dataclass
class LearningContext:
    session: Session
    catalog: Catalog
    tz: ZoneInfo
    now: datetime
    prefs: Preferences
    srs: SRS

    @classmethod
    def create(cls, session: Session, catalog: Catalog, tz: ZoneInfo, now: datetime | None = None) -> LearningContext:
        """``tz`` is the fallback; the learner's preferred time zone wins when set."""
        prefs = load_preferences(session)
        if prefs.timezone:
            with contextlib.suppress(ZoneInfoNotFoundError, ValueError):
                tz = ZoneInfo(prefs.timezone)
        return cls(
            session=session,
            catalog=catalog,
            tz=tz,
            now=now or datetime.now(UTC),
            prefs=prefs,
            srs=SRS(prefs.desired_retention),
        )

    @property
    def today(self) -> date:
        return self.now.astimezone(self.tz).date()

    def day_start_utc(self, day: date | None = None) -> datetime:
        """Start of a local calendar day, as a UTC datetime."""
        return datetime.combine(day or self.today, time.min, tzinfo=self.tz).astimezone(UTC)

    def rewarder(self) -> Rewarder:
        return Rewarder(
            session=self.session,
            catalog=self.catalog,
            now=self.now,
            today=self.today,
            daily_goal=self.prefs.daily_goal_xp,
        )
