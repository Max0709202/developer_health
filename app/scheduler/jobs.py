"""Translation of stored reminders into scheduler jobs, plus housekeeping.

The scheduler is always a projection of the database: any change to a reminder
calls :meth:`ReminderScheduler.sync`, which rebuilds the job table from
scratch.  That is a few milliseconds of work and removes an entire class of
"the old schedule is still running" bugs.
"""

from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from typing import Optional

from app.database.models import Kind, Reminder, RepeatType, parse_hhmm
from app.utils.logging_setup import get_logger

log = get_logger("jobs")

REMINDER_PREFIX = "reminder-"

DAY_OF_WEEK = {
    RepeatType.DAILY: None,
    RepeatType.WEEKDAYS: "mon-fri",
    RepeatType.WEEKENDS: "sat,sun",
}


class ReminderScheduler:
    """Keeps APScheduler in sync with the reminders table."""

    def __init__(self, scheduler, repo, settings, notifier, tracker=None) -> None:
        self.scheduler = scheduler
        self.repo = repo
        self.settings = settings
        self.notifier = notifier
        self.tracker = tracker
        self._on_change = None

    def set_change_callback(self, callback) -> None:
        """Called after every sync so the dashboard can refresh 'next reminder'."""
        self._on_change = callback

    # =======================================================================
    # Reminder jobs
    # =======================================================================
    def sync(self, anchor: Optional[datetime] = None) -> int:
        """Rebuild every reminder job.  Returns the number scheduled."""
        self.scheduler.cancel_prefix(REMINDER_PREFIX)
        count = 0
        for reminder in self.repo.list_reminders(enabled_only=True):
            if self._schedule_reminder(reminder, anchor=anchor):
                count += 1
        log.info("Scheduled %s reminder job(s)", count)
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:  # pragma: no cover
                log.exception("Schedule change callback failed")
        return count

    def _schedule_reminder(self, reminder: Reminder, anchor: Optional[datetime] = None) -> bool:
        job_id = f"{REMINDER_PREFIX}{reminder.id}"

        if reminder.kind == Kind.INTERVAL:
            minutes = int(reminder.interval_minutes or
                          self.settings.get_int("default_interval_minutes", 50))
            start_at = (anchor or datetime.now()) + timedelta(minutes=minutes)
            self.scheduler.schedule_interval(
                job_id=job_id,
                minutes=minutes,
                func=self.fire,
                args=(reminder.id,),
                start_at=start_at,
                name=reminder.title,
            )
            return True

        clock = parse_hhmm(reminder.time)
        if clock is None:
            log.warning("Reminder #%s has no valid time (%r)", reminder.id, reminder.time)
            return False

        if reminder.repeat_type == RepeatType.ONCE:
            run_at = datetime.combine(datetime.now().date(), clock)
            if run_at <= datetime.now():
                run_at += timedelta(days=1)
            self.scheduler.schedule_once(
                job_id=job_id, run_at=run_at, func=self.fire,
                args=(reminder.id,), name=reminder.title,
            )
            return True

        self.scheduler.schedule_cron(
            job_id=job_id,
            hour=clock.hour,
            minute=clock.minute,
            func=self.fire,
            args=(reminder.id,),
            day_of_week=DAY_OF_WEEK.get(reminder.repeat_type),
            name=reminder.title,
        )
        return True

    def fire(self, reminder_id: int) -> None:
        """Job entry point - reloads the reminder so edits take effect at once."""
        reminder = self.repo.get_reminder(reminder_id)
        if reminder is None or not reminder.enabled:
            self.scheduler.cancel(f"{REMINDER_PREFIX}{reminder_id}")
            return

        # Interval reminders only make sense while the user is actually working.
        if reminder.kind == Kind.INTERVAL and self.tracker is not None:
            if not self.tracker.state.active:
                log.debug("Skipping %r - no active work session", reminder.title)
                return

        self.notifier.notify(reminder)

        if reminder.repeat_type == RepeatType.ONCE:
            self.repo.set_reminder_enabled(reminder_id, False)
            self.scheduler.cancel(f"{REMINDER_PREFIX}{reminder_id}")

    # =======================================================================
    # Session-driven rescheduling
    # =======================================================================
    def on_session_started(self) -> None:
        """Re-anchor interval reminders to the start of the work session.

        This is what makes "unlocked at 09:00, next reminder at 09:50" true,
        instead of firing 30 seconds after the user sits down.
        """
        self.sync(anchor=datetime.now())

    def on_break_taken(self) -> None:
        """Restart movement-style timers after a genuine break."""
        now = datetime.now()
        for reminder in self.repo.list_reminders(kind=Kind.INTERVAL, enabled_only=True):
            if reminder.category in ("movement", "circulation", "posture"):
                self._schedule_reminder(reminder, anchor=now)
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:  # pragma: no cover
                pass

    def next_reminder(self) -> Optional[tuple]:
        return self.scheduler.next_reminder_job()

    # =======================================================================
    # Housekeeping jobs
    # =======================================================================
    def install_maintenance_jobs(self) -> None:
        self.scheduler.schedule_interval(
            job_id="maint-stats",
            minutes=5,
            func=self._refresh_stats,
            start_at=datetime.now() + timedelta(minutes=5),
            name="Refresh daily statistics",
        )
        self.scheduler.schedule_cron(
            job_id="maint-rollover", hour=0, minute=1, func=self._midnight_rollover,
            name="Daily rollover",
        )
        self.scheduler.schedule_cron(
            job_id="maint-purge", hour=3, minute=30, func=self._purge,
            name="Purge old records",
        )
        log.info("Maintenance jobs installed")

    def _refresh_stats(self) -> None:
        try:
            if self.tracker is not None:
                self.tracker.flush()
            self.repo.expire_pending_events(
                self.settings.get_int("auto_dismiss_minutes", 30)
            )
            self.repo.recompute_day()
        except Exception:
            log.exception("Statistics refresh failed")

    def _midnight_rollover(self) -> None:
        try:
            yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
            self.repo.recompute_day(yesterday)
            self.repo.recompute_day()
            # A fixed 'once' reminder that already ran can be re-armed tomorrow.
            self.sync()
            log.info("Midnight rollover complete for %s", yesterday)
        except Exception:
            log.exception("Midnight rollover failed")

    def _purge(self) -> None:
        try:
            self.repo.purge_older_than(self.settings.get_int("data_retention_days", 365))
        except Exception:
            log.exception("Purge failed")
