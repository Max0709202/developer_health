"""Typed records returned by the repository.

Timestamps are stored as ISO-8601 strings in *local* time, and ``day`` is the
local calendar date.  A health app is a fundamentally local-time product: a
break at 23:50 belongs to that evening, not to the next UTC day.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime
from typing import Any, Optional

ISO = "%Y-%m-%d %H:%M:%S"
DAY_FMT = "%Y-%m-%d"


def now_iso() -> str:
    return datetime.now().strftime(ISO)


def today_str() -> str:
    return date.today().strftime(DAY_FMT)


def to_day(value: "date | datetime | str") -> str:
    if isinstance(value, str):
        return value[:10]
    if isinstance(value, datetime):
        return value.strftime(DAY_FMT)
    return value.strftime(DAY_FMT)


def parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(value[:19], ISO)
    except ValueError:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None


def parse_hhmm(value: Optional[str]) -> Optional[dtime]:
    if not value:
        return None
    try:
        hour, minute = value.split(":")[:2]
        return dtime(int(hour), int(minute))
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Enumerations (plain strings so they round-trip through SQLite unchanged)
# ---------------------------------------------------------------------------
class Priority:
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    ALL = (LOW, MEDIUM, HIGH)


class Kind:
    INTERVAL = "interval"
    FIXED = "fixed"


class RepeatType:
    DAILY = "daily"
    WEEKDAYS = "weekdays"
    WEEKENDS = "weekends"
    ONCE = "once"
    INTERVAL = "interval"
    ALL = (DAILY, WEEKDAYS, WEEKENDS, ONCE, INTERVAL)


class Action:
    PENDING = "pending"
    DONE = "done"
    SNOOZE = "snooze"
    SKIP = "skip"
    IGNORED = "ignored"
    DISMISSED = "dismissed"


class Category:
    EYES = "eyes"
    MOVEMENT = "movement"
    POSTURE = "posture"
    HYDRATION = "hydration"
    NUTRITION = "nutrition"
    WRISTS = "wrists"
    CIRCULATION = "circulation"
    SLEEP = "sleep"
    MEDICATION = "medication"
    GENERAL = "general"


class ActivityKind:
    WATER = "water"
    EYE_BREAK = "eye_break"
    POSTURE_CHECK = "posture_check"
    BREAK = "break"
    WALK = "walk"
    STRETCH = "stretch"


@dataclass
class Reminder:
    id: int = 0
    slug: Optional[str] = None
    title: str = ""
    description: str = ""
    body: str = ""
    category: str = Category.GENERAL
    kind: str = Kind.INTERVAL
    interval_minutes: Optional[int] = None
    time: Optional[str] = None
    repeat_type: str = RepeatType.DAILY
    priority: str = Priority.LOW
    escalate: bool = True
    builtin: bool = False
    enabled: bool = True
    sort_order: int = 100
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Reminder":
        return cls(
            id=row["id"],
            slug=row["slug"],
            title=row["title"],
            description=row["description"],
            body=row["body"],
            category=row["category"],
            kind=row["kind"],
            interval_minutes=row["interval_minutes"],
            time=row["time"],
            repeat_type=row["repeat_type"],
            priority=row["priority"],
            escalate=bool(row["escalate"]),
            builtin=bool(row["builtin"]),
            enabled=bool(row["enabled"]),
            sort_order=row["sort_order"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def schedule_label(self) -> str:
        if self.kind == Kind.INTERVAL:
            minutes = self.interval_minutes or 0
            if minutes % 60 == 0 and minutes >= 60:
                hours = minutes // 60
                return f"Every {hours} hour{'s' if hours > 1 else ''}"
            return f"Every {minutes} minutes"
        repeat = {
            RepeatType.DAILY: "daily",
            RepeatType.WEEKDAYS: "Mon-Fri",
            RepeatType.WEEKENDS: "Sat-Sun",
            RepeatType.ONCE: "once",
        }.get(self.repeat_type, self.repeat_type)
        return f"{self.time or '--:--'} {repeat}"

    def notification_text(self) -> str:
        return self.body or self.description or self.title


@dataclass
class ReminderEvent:
    id: int = 0
    reminder_id: Optional[int] = None
    reminder_title: str = ""
    category: str = Category.GENERAL
    priority: str = Priority.LOW
    fired_at: str = ""
    responded_at: Optional[str] = None
    action: str = Action.PENDING
    escalation_level: int = 0
    day: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "ReminderEvent":
        return cls(
            id=row["id"],
            reminder_id=row["reminder_id"],
            reminder_title=row["reminder_title"],
            category=row["category"],
            priority=row["priority"],
            fired_at=row["fired_at"],
            responded_at=row["responded_at"],
            action=row["action"],
            escalation_level=row["escalation_level"],
            day=row["day"],
        )


@dataclass
class WorkSession:
    id: int = 0
    started_at: str = ""
    ended_at: Optional[str] = None
    active_seconds: int = 0
    idle_seconds: int = 0
    source: str = "activity"
    day: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "WorkSession":
        return cls(
            id=row["id"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            active_seconds=row["active_seconds"],
            idle_seconds=row["idle_seconds"],
            source=row["source"],
            day=row["day"],
        )

    @property
    def is_open(self) -> bool:
        return self.ended_at is None


@dataclass
class HealthCheck:
    id: int = 0
    checked_at: str = ""
    day: str = ""
    trigger: str = "startup"
    medication: Optional[str] = None
    energy: Optional[int] = None
    stress: Optional[int] = None
    discomfort: Optional[int] = None
    note: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "HealthCheck":
        return cls(
            id=row["id"],
            checked_at=row["checked_at"],
            day=row["day"],
            trigger=row["trigger"],
            medication=row["medication"],
            energy=row["energy"],
            stress=row["stress"],
            discomfort=row["discomfort"],
            note=row["note"],
        )


@dataclass
class DailyStats:
    day: str = ""
    usage_seconds: int = 0
    breaks_taken: int = 0
    reminders_fired: int = 0
    reminders_completed: int = 0
    reminders_ignored: int = 0
    reminders_snoozed: int = 0
    reminders_skipped: int = 0
    water_glasses: int = 0
    eye_breaks: int = 0
    posture_checks: int = 0
    medication_status: str = "unknown"
    health_score: int = 0
    updated_at: str = ""
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "DailyStats":
        return cls(**{key: row[key] for key in row.keys() if key != "extra"})

    @property
    def usage_label(self) -> str:
        hours, remainder = divmod(max(0, self.usage_seconds), 3600)
        return f"{hours}h {remainder // 60:02d}m"

    @property
    def compliance(self) -> float:
        """Fraction of fired reminders the user acted on (0.0 - 1.0)."""
        responded = self.reminders_completed
        total = self.reminders_fired
        return responded / total if total else 0.0


def row_to_dict(row: Optional[sqlite3.Row]) -> dict:
    return {key: row[key] for key in row.keys()} if row is not None else {}


def coerce_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
