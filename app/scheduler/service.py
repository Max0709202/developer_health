"""Scheduler service.

Wraps a single APScheduler ``BackgroundScheduler``.  Jobs are held in memory
and rebuilt from the database on every start: reminders change often and a
persisted job store would happily resurrect a reminder the user deleted while
the app was closed.

Two behaviours matter for a machine that sleeps:

``coalesce=True``
    After a laptop wakes from three hours of sleep, a 20-minute reminder has
    "missed" nine runs.  Coalescing collapses them into one.
``misfire_grace_time``
    A job that could not run on time still runs if the machine came back
    within the grace window, and is otherwise dropped rather than queued.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Callable, Dict, Optional

from app.utils.logging_setup import get_logger

log = get_logger("scheduler")

DEFERRED_RETRY_JOB = "deferred-retry"


class SchedulerService:
    """Thin, defensive facade over APScheduler."""

    def __init__(self, timezone: Optional[str] = None) -> None:
        from apscheduler.schedulers.background import BackgroundScheduler

        self._scheduler = BackgroundScheduler(
            timezone=timezone,
            job_defaults={
                "coalesce": True,
                "max_instances": 1,
                "misfire_grace_time": 300,
            },
        )
        self._lock = threading.RLock()
        self._started = False

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        with self._lock:
            if not self._started:
                self._scheduler.start()
                self._started = True
                log.info("Scheduler started")

    def shutdown(self, wait: bool = False) -> None:
        with self._lock:
            if self._started:
                try:
                    self._scheduler.shutdown(wait=wait)
                except Exception:  # pragma: no cover
                    log.exception("Scheduler shutdown failed")
                self._started = False
                log.info("Scheduler stopped")

    @property
    def running(self) -> bool:
        return self._started

    # -- generic job management --------------------------------------------
    def cancel(self, job_id: str) -> None:
        try:
            self._scheduler.remove_job(job_id)
        except Exception:
            pass  # already gone or never existed - both fine

    def cancel_prefix(self, prefix: str) -> None:
        for job in list(self._scheduler.get_jobs()):
            if job.id.startswith(prefix):
                self.cancel(job.id)

    def has_job(self, job_id: str) -> bool:
        return self._scheduler.get_job(job_id) is not None

    def jobs(self) -> list:
        return list(self._scheduler.get_jobs())

    def next_run_time(self, job_id: str) -> Optional[datetime]:
        job = self._scheduler.get_job(job_id)
        return getattr(job, "next_run_time", None) if job else None

    def next_reminder_job(self) -> Optional[tuple]:
        """Return ``(name, when)`` for the soonest reminder, if any."""
        upcoming = [
            (job.name or job.id, job.next_run_time)
            for job in self._scheduler.get_jobs()
            if job.id.startswith("reminder-") and job.next_run_time is not None
        ]
        if not upcoming:
            return None
        return min(upcoming, key=lambda item: item[1])

    def schedule_once(
        self,
        job_id: str,
        run_at: datetime,
        func: Callable,
        args: tuple = (),
        kwargs: Optional[Dict] = None,
        name: Optional[str] = None,
    ) -> None:
        from apscheduler.triggers.date import DateTrigger

        self._add(job_id, DateTrigger(run_date=run_at), func, args, kwargs, name)

    def schedule_interval(
        self,
        job_id: str,
        minutes: int,
        func: Callable,
        args: tuple = (),
        kwargs: Optional[Dict] = None,
        start_at: Optional[datetime] = None,
        name: Optional[str] = None,
    ) -> None:
        from apscheduler.triggers.interval import IntervalTrigger

        start_at = start_at or (datetime.now() + timedelta(minutes=minutes))
        trigger = IntervalTrigger(minutes=max(1, minutes), start_date=start_at)
        self._add(job_id, trigger, func, args, kwargs, name)

    def schedule_cron(
        self,
        job_id: str,
        hour: int,
        minute: int,
        func: Callable,
        args: tuple = (),
        kwargs: Optional[Dict] = None,
        day_of_week: Optional[str] = None,
        name: Optional[str] = None,
    ) -> None:
        from apscheduler.triggers.cron import CronTrigger

        trigger = CronTrigger(hour=hour, minute=minute, day_of_week=day_of_week)
        self._add(job_id, trigger, func, args, kwargs, name)

    def _add(self, job_id, trigger, func, args, kwargs, name) -> None:
        try:
            self._scheduler.add_job(
                func,
                trigger=trigger,
                id=job_id,
                name=name or job_id,
                args=tuple(args or ()),
                kwargs=dict(kwargs or {}),
                replace_existing=True,
            )
            log.debug("Scheduled %s (%s)", job_id, trigger)
        except Exception:
            log.exception("Could not schedule job %s", job_id)

    # -- deferred delivery retry -------------------------------------------
    def ensure_deferred_retry(self, func: Callable, seconds: int = 60) -> None:
        """Poll once a minute while notifications are held back."""
        if self.has_job(DEFERRED_RETRY_JOB):
            return
        from apscheduler.triggers.interval import IntervalTrigger

        self._add(
            DEFERRED_RETRY_JOB,
            IntervalTrigger(seconds=seconds),
            self._run_deferred_retry,
            (func,),
            None,
            "Retry held notifications",
        )

    def _run_deferred_retry(self, func: Callable) -> None:
        try:
            func()
        finally:
            # Stop polling as soon as the queue drains.
            from app.notifications.manager import NotificationManager  # noqa: F401

            owner = getattr(func, "__self__", None)
            if owner is not None and getattr(owner, "deferred_count", lambda: 0)() == 0:
                self.cancel(DEFERRED_RETRY_JOB)
