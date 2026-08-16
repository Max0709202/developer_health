"""Data access layer.

Every SQL statement in the application lives here.  The GUI, the scheduler and
the notification manager all talk to these functions, which keeps the schema
in one place and makes the rest of the code trivially testable.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable, Optional

from app.database.connection import Database, get_database
from app.database.models import (
    Action,
    ActivityKind,
    Category,
    DailyStats,
    HealthCheck,
    Kind,
    Priority,
    Reminder,
    ReminderEvent,
    RepeatType,
    WorkSession,
    now_iso,
    parse_dt,
    to_day,
    today_str,
)
from app.utils.logging_setup import get_logger

log = get_logger("repo")


class Repository:
    """Facade over the database.  Construct once and share."""

    def __init__(self, db: Optional[Database] = None) -> None:
        self.db = db or get_database()

    # =======================================================================
    # Settings
    # =======================================================================
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self.db.query_one("SELECT value FROM settings WHERE key = ?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.db.execute(
            """
            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT (key) DO UPDATE SET value = excluded.value,
                                            updated_at = excluded.updated_at
            """,
            (key, str(value), now_iso()),
        )

    def all_settings(self) -> dict:
        return {row["key"]: row["value"] for row in self.db.query("SELECT key, value FROM settings")}

    # =======================================================================
    # Reminders
    # =======================================================================
    def list_reminders(
        self,
        kind: Optional[str] = None,
        enabled_only: bool = False,
        category: Optional[str] = None,
    ) -> list:
        sql = "SELECT * FROM reminders WHERE 1 = 1"
        params: list = []
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        if enabled_only:
            sql += " AND enabled = 1"
        if category:
            sql += " AND category = ?"
            params.append(category)
        sql += " ORDER BY sort_order, kind, COALESCE(interval_minutes, 0), time, title"
        return [Reminder.from_row(row) for row in self.db.query(sql, params)]

    def get_reminder(self, reminder_id: int) -> Optional[Reminder]:
        row = self.db.query_one("SELECT * FROM reminders WHERE id = ?", (reminder_id,))
        return Reminder.from_row(row) if row else None

    def get_reminder_by_slug(self, slug: str) -> Optional[Reminder]:
        row = self.db.query_one("SELECT * FROM reminders WHERE slug = ?", (slug,))
        return Reminder.from_row(row) if row else None

    def create_reminder(self, reminder: Reminder) -> int:
        timestamp = now_iso()
        reminder_id = self.db.execute(
            """
            INSERT INTO reminders (slug, title, description, body, category, kind,
                                   interval_minutes, time, repeat_type, priority,
                                   escalate, builtin, enabled, sort_order,
                                   created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                reminder.slug,
                reminder.title,
                reminder.description,
                reminder.body,
                reminder.category,
                reminder.kind,
                reminder.interval_minutes,
                reminder.time,
                reminder.repeat_type,
                reminder.priority,
                int(reminder.escalate),
                int(reminder.builtin),
                int(reminder.enabled),
                reminder.sort_order,
                timestamp,
                timestamp,
            ),
        )
        log.info("Created reminder #%s %r", reminder_id, reminder.title)
        return reminder_id

    def update_reminder(self, reminder: Reminder) -> None:
        self.db.execute(
            """
            UPDATE reminders
               SET title = ?, description = ?, body = ?, category = ?, kind = ?,
                   interval_minutes = ?, time = ?, repeat_type = ?, priority = ?,
                   escalate = ?, enabled = ?, sort_order = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                reminder.title,
                reminder.description,
                reminder.body,
                reminder.category,
                reminder.kind,
                reminder.interval_minutes,
                reminder.time,
                reminder.repeat_type,
                reminder.priority,
                int(reminder.escalate),
                int(reminder.enabled),
                reminder.sort_order,
                now_iso(),
                reminder.id,
            ),
        )

    def delete_reminder(self, reminder_id: int) -> None:
        self.db.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
        log.info("Deleted reminder #%s", reminder_id)

    def set_reminder_enabled(self, reminder_id: int, enabled: bool) -> None:
        self.db.execute(
            "UPDATE reminders SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), now_iso(), reminder_id),
        )

    def upsert_builtin(self, reminder: Reminder) -> int:
        """Insert a built-in reminder, preserving user edits on later runs.

        Only fields the user cannot edit are refreshed, so upgrading the app
        never silently re-enables something the user switched off.
        """
        existing = self.get_reminder_by_slug(reminder.slug or "")
        if existing is None:
            reminder.builtin = True
            return self.create_reminder(reminder)
        self.db.execute(
            "UPDATE reminders SET category = ?, builtin = 1, updated_at = ? WHERE id = ?",
            (reminder.category, now_iso(), existing.id),
        )
        return existing.id

    # =======================================================================
    # Reminder events
    # =======================================================================
    def record_fired(self, reminder: Reminder, when: Optional[datetime] = None) -> int:
        when = when or datetime.now()
        return self.db.execute(
            """
            INSERT INTO reminder_events (reminder_id, reminder_title, category, priority,
                                         fired_at, action, escalation_level, day)
            VALUES (?, ?, ?, ?, ?, 'pending', 0, ?)
            """,
            (
                reminder.id or None,
                reminder.title,
                reminder.category,
                reminder.priority,
                when.strftime("%Y-%m-%d %H:%M:%S"),
                to_day(when),
            ),
        )

    def respond_to_event(self, event_id: int, action: str) -> None:
        self.db.execute(
            "UPDATE reminder_events SET action = ?, responded_at = ? WHERE id = ?",
            (action, now_iso(), event_id),
        )

    def set_event_escalation(self, event_id: int, level: int) -> None:
        self.db.execute(
            "UPDATE reminder_events SET escalation_level = ? WHERE id = ?", (level, event_id)
        )

    def get_event(self, event_id: int) -> Optional[ReminderEvent]:
        row = self.db.query_one("SELECT * FROM reminder_events WHERE id = ?", (event_id,))
        return ReminderEvent.from_row(row) if row else None

    def pending_events(self) -> list:
        rows = self.db.query(
            "SELECT * FROM reminder_events WHERE action = 'pending' ORDER BY fired_at"
        )
        return [ReminderEvent.from_row(row) for row in rows]

    def expire_pending_events(self, older_than_minutes: int = 30) -> int:
        """Mark long-unanswered reminders as ignored.  Returns the row count."""
        cutoff = (datetime.now() - timedelta(minutes=older_than_minutes)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        with self.db.cursor() as cur:
            cur.execute(
                "UPDATE reminder_events SET action = 'ignored' "
                "WHERE action = 'pending' AND fired_at < ?",
                (cutoff,),
            )
            return cur.rowcount

    def events_for_day(self, day: Optional[str] = None) -> list:
        day = day or today_str()
        rows = self.db.query(
            "SELECT * FROM reminder_events WHERE day = ? ORDER BY fired_at DESC", (day,)
        )
        return [ReminderEvent.from_row(row) for row in rows]

    def last_fired_at(self, reminder_id: int) -> Optional[datetime]:
        row = self.db.query_one(
            "SELECT MAX(fired_at) AS last FROM reminder_events WHERE reminder_id = ?",
            (reminder_id,),
        )
        return parse_dt(row["last"]) if row and row["last"] else None

    def skipped_today(self, reminder_id: int, day: Optional[str] = None) -> bool:
        """True when the user chose 'Skip today' for this reminder."""
        day = day or today_str()
        row = self.db.query_one(
            "SELECT 1 FROM reminder_events WHERE reminder_id = ? AND day = ? AND action = 'skip' "
            "LIMIT 1",
            (reminder_id, day),
        )
        return row is not None

    def most_ignored_reminder(self, start_day: str, end_day: str) -> Optional[tuple]:
        row = self.db.query_one(
            """
            SELECT reminder_title, COUNT(*) AS ignored
              FROM reminder_events
             WHERE day BETWEEN ? AND ? AND action IN ('ignored', 'skip')
             GROUP BY reminder_title
             ORDER BY ignored DESC
             LIMIT 1
            """,
            (start_day, end_day),
        )
        return (row["reminder_title"], row["ignored"]) if row else None

    # =======================================================================
    # Work sessions
    # =======================================================================
    def open_session(self) -> Optional[WorkSession]:
        row = self.db.query_one(
            "SELECT * FROM work_sessions WHERE ended_at IS NULL ORDER BY started_at DESC LIMIT 1"
        )
        return WorkSession.from_row(row) if row else None

    def start_session(self, source: str = "activity") -> WorkSession:
        existing = self.open_session()
        if existing is not None:
            return existing
        now = datetime.now()
        session_id = self.db.execute(
            "INSERT INTO work_sessions (started_at, source, day) VALUES (?, ?, ?)",
            (now.strftime("%Y-%m-%d %H:%M:%S"), source, to_day(now)),
        )
        log.info("Work session #%s started (%s)", session_id, source)
        return WorkSession(
            id=session_id,
            started_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            source=source,
            day=to_day(now),
        )

    def end_session(self, session_id: int) -> None:
        self.db.execute(
            "UPDATE work_sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
            (now_iso(), session_id),
        )
        log.info("Work session #%s ended", session_id)

    def close_stale_sessions(self, max_hours: int = 16) -> None:
        """Close sessions left open by a crash or a hard power-off."""
        cutoff = (datetime.now() - timedelta(hours=max_hours)).strftime("%Y-%m-%d %H:%M:%S")
        self.db.execute(
            "UPDATE work_sessions SET ended_at = started_at WHERE ended_at IS NULL "
            "AND started_at < ?",
            (cutoff,),
        )

    def add_active_seconds(self, session_id: int, seconds: int, idle: int = 0) -> None:
        self.db.execute(
            "UPDATE work_sessions SET active_seconds = active_seconds + ?, "
            "idle_seconds = idle_seconds + ? WHERE id = ?",
            (int(seconds), int(idle), session_id),
        )

    def usage_seconds(self, day: Optional[str] = None) -> int:
        day = day or today_str()
        return int(
            self.db.scalar(
                "SELECT COALESCE(SUM(active_seconds), 0) FROM work_sessions WHERE day = ?", (day,)
            )
        )

    def sessions_for_day(self, day: Optional[str] = None) -> list:
        day = day or today_str()
        rows = self.db.query("SELECT * FROM work_sessions WHERE day = ? ORDER BY started_at", (day,))
        return [WorkSession.from_row(row) for row in rows]

    # =======================================================================
    # Health checks
    # =======================================================================
    def save_health_check(self, check: HealthCheck) -> int:
        now = datetime.now()
        check_id = self.db.execute(
            """
            INSERT INTO health_checks (checked_at, day, trigger, medication,
                                       energy, stress, discomfort, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                check.checked_at or now.strftime("%Y-%m-%d %H:%M:%S"),
                check.day or to_day(now),
                check.trigger,
                check.medication,
                check.energy,
                check.stress,
                check.discomfort,
                check.note,
            ),
        )
        log.info("Saved health check #%s (medication=%s)", check_id, check.medication)
        return check_id

    def latest_health_check(self, day: Optional[str] = None) -> Optional[HealthCheck]:
        if day:
            row = self.db.query_one(
                "SELECT * FROM health_checks WHERE day = ? ORDER BY checked_at DESC LIMIT 1", (day,)
            )
        else:
            row = self.db.query_one(
                "SELECT * FROM health_checks ORDER BY checked_at DESC LIMIT 1"
            )
        return HealthCheck.from_row(row) if row else None

    def medication_status(self, day: Optional[str] = None) -> str:
        """'yes' / 'no' / 'later' / 'unknown' for the given day."""
        day = day or today_str()
        row = self.db.query_one(
            "SELECT medication FROM health_checks WHERE day = ? AND medication = 'yes' LIMIT 1",
            (day,),
        )
        if row:
            return "yes"
        row = self.db.query_one(
            "SELECT medication FROM health_checks WHERE day = ? AND medication IS NOT NULL "
            "ORDER BY checked_at DESC LIMIT 1",
            (day,),
        )
        return row["medication"] if row else "unknown"

    def health_checks_between(self, start_day: str, end_day: str) -> list:
        rows = self.db.query(
            "SELECT * FROM health_checks WHERE day BETWEEN ? AND ? ORDER BY checked_at",
            (start_day, end_day),
        )
        return [HealthCheck.from_row(row) for row in rows]

    def had_health_check_recently(self, minutes: int = 90) -> bool:
        """Used to avoid re-asking the check after a quick screen lock."""
        cutoff = (datetime.now() - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")
        row = self.db.query_one(
            "SELECT 1 FROM health_checks WHERE checked_at >= ? LIMIT 1", (cutoff,)
        )
        return row is not None

    # =======================================================================
    # Activity log
    # =======================================================================
    def log_activity(self, kind: str, amount: int = 1, note: str = "") -> int:
        now = datetime.now()
        return self.db.execute(
            "INSERT INTO activity_log (logged_at, day, kind, amount, note) VALUES (?, ?, ?, ?, ?)",
            (now.strftime("%Y-%m-%d %H:%M:%S"), to_day(now), kind, amount, note),
        )

    def activity_count(self, kind: str, day: Optional[str] = None) -> int:
        day = day or today_str()
        return int(
            self.db.scalar(
                "SELECT COALESCE(SUM(amount), 0) FROM activity_log WHERE day = ? AND kind = ?",
                (day, kind),
            )
        )

    def undo_last_activity(self, kind: str, day: Optional[str] = None) -> bool:
        day = day or today_str()
        row = self.db.query_one(
            "SELECT id FROM activity_log WHERE day = ? AND kind = ? ORDER BY logged_at DESC LIMIT 1",
            (day, kind),
        )
        if row is None:
            return False
        self.db.execute("DELETE FROM activity_log WHERE id = ?", (row["id"],))
        return True

    # =======================================================================
    # Daily statistics
    # =======================================================================
    def recompute_day(self, day: Optional[str] = None) -> DailyStats:
        """Rebuild the cached rollup for ``day`` from the source tables."""
        from app.health.scoring import compute_health_score  # local: avoids a cycle

        day = day or today_str()
        counts = {
            row["action"]: row["n"]
            for row in self.db.query(
                "SELECT action, COUNT(*) AS n FROM reminder_events WHERE day = ? GROUP BY action",
                (day,),
            )
        }
        stats = DailyStats(
            day=day,
            usage_seconds=self.usage_seconds(day),
            breaks_taken=self.activity_count(ActivityKind.BREAK, day),
            reminders_fired=sum(counts.values()),
            reminders_completed=counts.get(Action.DONE, 0),
            reminders_ignored=counts.get(Action.IGNORED, 0),
            reminders_snoozed=counts.get(Action.SNOOZE, 0),
            reminders_skipped=counts.get(Action.SKIP, 0),
            water_glasses=self.activity_count(ActivityKind.WATER, day),
            eye_breaks=self.activity_count(ActivityKind.EYE_BREAK, day),
            posture_checks=self.activity_count(ActivityKind.POSTURE_CHECK, day),
            medication_status=self.medication_status(day),
            updated_at=now_iso(),
        )
        stats.health_score = compute_health_score(stats)
        self._store_daily_stats(stats)
        return stats

    def _store_daily_stats(self, stats: DailyStats) -> None:
        self.db.execute(
            """
            INSERT INTO daily_stats (day, usage_seconds, breaks_taken, reminders_fired,
                                     reminders_completed, reminders_ignored, reminders_snoozed,
                                     reminders_skipped, water_glasses, eye_breaks, posture_checks,
                                     medication_status, health_score, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (day) DO UPDATE SET
                usage_seconds = excluded.usage_seconds,
                breaks_taken = excluded.breaks_taken,
                reminders_fired = excluded.reminders_fired,
                reminders_completed = excluded.reminders_completed,
                reminders_ignored = excluded.reminders_ignored,
                reminders_snoozed = excluded.reminders_snoozed,
                reminders_skipped = excluded.reminders_skipped,
                water_glasses = excluded.water_glasses,
                eye_breaks = excluded.eye_breaks,
                posture_checks = excluded.posture_checks,
                medication_status = excluded.medication_status,
                health_score = excluded.health_score,
                updated_at = excluded.updated_at
            """,
            (
                stats.day,
                stats.usage_seconds,
                stats.breaks_taken,
                stats.reminders_fired,
                stats.reminders_completed,
                stats.reminders_ignored,
                stats.reminders_snoozed,
                stats.reminders_skipped,
                stats.water_glasses,
                stats.eye_breaks,
                stats.posture_checks,
                stats.medication_status,
                stats.health_score,
                stats.updated_at,
            ),
        )

    def get_daily_stats(self, day: Optional[str] = None) -> DailyStats:
        day = day or today_str()
        row = self.db.query_one("SELECT * FROM daily_stats WHERE day = ?", (day,))
        if row is None:
            return self.recompute_day(day)
        return DailyStats.from_row(row)

    def stats_range(self, start_day: str, end_day: str) -> list:
        rows = self.db.query(
            "SELECT * FROM daily_stats WHERE day BETWEEN ? AND ? ORDER BY day", (start_day, end_day)
        )
        return [DailyStats.from_row(row) for row in rows]

    def recompute_range(self, days: int = 7, end: Optional[date] = None) -> list:
        end = end or date.today()
        return [self.recompute_day((end - timedelta(days=offset)).strftime("%Y-%m-%d"))
                for offset in reversed(range(days))]

    # =======================================================================
    # Assistant
    # =======================================================================
    def log_assistant(self, question: str, answer: str, topic: str = "general") -> int:
        now = datetime.now()
        return self.db.execute(
            "INSERT INTO assistant_log (asked_at, day, question, answer, topic) "
            "VALUES (?, ?, ?, ?, ?)",
            (now.strftime("%Y-%m-%d %H:%M:%S"), to_day(now), question, answer, topic),
        )

    def assistant_history(self, limit: int = 20) -> list:
        rows = self.db.query(
            "SELECT * FROM assistant_log ORDER BY asked_at DESC LIMIT ?", (limit,)
        )
        return [dict(row) for row in rows][::-1]

    def clear_assistant_history(self) -> None:
        self.db.execute("DELETE FROM assistant_log")

    # =======================================================================
    # Maintenance
    # =======================================================================
    def purge_older_than(self, days: int) -> None:
        """Retention policy - keeps the database small on multi-year use."""
        cutoff = (date.today() - timedelta(days=days)).strftime("%Y-%m-%d")
        for table in ("reminder_events", "work_sessions", "health_checks",
                      "activity_log", "assistant_log"):
            self.db.execute(f"DELETE FROM {table} WHERE day < ?", (cutoff,))
        self.db.execute("DELETE FROM daily_stats WHERE day < ?", (cutoff,))
        log.info("Purged records older than %s", cutoff)


_REPO: Optional[Repository] = None


def get_repository() -> Repository:
    global _REPO
    if _REPO is None:
        _REPO = Repository()
    return _REPO


def reset_repository() -> None:
    global _REPO
    _REPO = None
