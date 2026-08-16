"""Tests for the parts of the guardian that do not need a display.

Everything below :mod:`app.gui` is deliberately Qt-free, so the database,
scoring, settings, notification policy and session detection can all be
exercised headlessly.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class GuardianTestCase(unittest.TestCase):
    """Base class giving each test an isolated database."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["DHG_DATA_DIR"] = self._tmp.name

        from app.database import connection
        from app.database.repository import Repository

        connection.reset_database_singleton()
        self.db = connection.Database(Path(self._tmp.name) / "test.db", encrypt=False).connect()
        self.repo = Repository(self.db)

        from app.settings.manager import SettingsManager

        self.settings = SettingsManager(self.repo)

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()
        os.environ.pop("DHG_DATA_DIR", None)


# ---------------------------------------------------------------------------
class TestSchema(GuardianTestCase):
    def test_tables_created(self) -> None:
        rows = self.db.query("SELECT name FROM sqlite_master WHERE type = 'table'")
        names = {row["name"] for row in rows}
        for table in ("settings", "reminders", "reminder_events", "work_sessions",
                      "health_checks", "activity_log", "daily_stats", "assistant_log"):
            self.assertIn(table, names)

    def test_user_version_stamped(self) -> None:
        from app.database.schema import SCHEMA_VERSION

        self.assertEqual(self.db.query_one("PRAGMA user_version")[0], SCHEMA_VERSION)


# ---------------------------------------------------------------------------
class TestReminders(GuardianTestCase):
    def test_crud_cycle(self) -> None:
        from app.database.models import Kind, Reminder

        reminder_id = self.repo.create_reminder(
            Reminder(title="Stand up", body="Move", kind=Kind.INTERVAL, interval_minutes=50)
        )
        reminder = self.repo.get_reminder(reminder_id)
        self.assertEqual(reminder.title, "Stand up")
        self.assertEqual(reminder.schedule_label, "Every 50 minutes")

        reminder.title = "Stand up and stretch"
        reminder.interval_minutes = 60
        self.repo.update_reminder(reminder)
        self.assertEqual(self.repo.get_reminder(reminder_id).schedule_label, "Every 1 hour")

        self.repo.set_reminder_enabled(reminder_id, False)
        self.assertFalse(self.repo.get_reminder(reminder_id).enabled)
        self.assertEqual(len(self.repo.list_reminders(enabled_only=True)), 0)

        self.repo.delete_reminder(reminder_id)
        self.assertIsNone(self.repo.get_reminder(reminder_id))

    def test_builtin_seeding_is_idempotent(self) -> None:
        from app.health.library import BUILTIN_REMINDERS, seed_builtin_reminders

        first = seed_builtin_reminders(self.repo)
        self.assertEqual(first, len(BUILTIN_REMINDERS))
        self.assertEqual(seed_builtin_reminders(self.repo), 0)
        self.assertEqual(len(self.repo.list_reminders()), len(BUILTIN_REMINDERS))

    def test_seeding_preserves_user_changes(self) -> None:
        """An upgrade must never re-enable something the user switched off."""
        from app.health.library import seed_builtin_reminders

        seed_builtin_reminders(self.repo)
        reminder = self.repo.get_reminder_by_slug("movement-50")
        reminder.enabled = False
        reminder.interval_minutes = 75
        self.repo.update_reminder(reminder)

        seed_builtin_reminders(self.repo)
        after = self.repo.get_reminder_by_slug("movement-50")
        self.assertFalse(after.enabled)
        self.assertEqual(after.interval_minutes, 75)

    def test_fixed_reminders_have_valid_times(self) -> None:
        from app.database.models import Kind, parse_hhmm
        from app.health.library import BUILTIN_REMINDERS

        for reminder in BUILTIN_REMINDERS:
            if reminder.kind == Kind.FIXED:
                self.assertIsNotNone(parse_hhmm(reminder.time), reminder.slug)
            else:
                self.assertGreater(reminder.interval_minutes or 0, 0, reminder.slug)


# ---------------------------------------------------------------------------
class TestEventsAndStats(GuardianTestCase):
    def _reminder(self, **kwargs):
        from app.database.models import Reminder

        defaults = dict(title="Break", category="movement", interval_minutes=50)
        defaults.update(kwargs)
        reminder = Reminder(**defaults)
        reminder.id = self.repo.create_reminder(reminder)
        return reminder

    def test_response_recording(self) -> None:
        from app.database.models import Action

        reminder = self._reminder()
        event_id = self.repo.record_fired(reminder)
        self.assertEqual(self.repo.get_event(event_id).action, Action.PENDING)

        self.repo.respond_to_event(event_id, Action.DONE)
        event = self.repo.get_event(event_id)
        self.assertEqual(event.action, Action.DONE)
        self.assertIsNotNone(event.responded_at)

    def test_skip_today_blocks_only_today(self) -> None:
        from app.database.models import Action

        reminder = self._reminder()
        event_id = self.repo.record_fired(reminder)
        self.repo.respond_to_event(event_id, Action.SKIP)
        self.assertTrue(self.repo.skipped_today(reminder.id))
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertFalse(self.repo.skipped_today(reminder.id, day=tomorrow))

    def test_expire_pending_events(self) -> None:
        reminder = self._reminder()
        old = datetime.now() - timedelta(hours=2)
        self.repo.record_fired(reminder, when=old)
        self.repo.record_fired(reminder)

        expired = self.repo.expire_pending_events(older_than_minutes=30)
        self.assertEqual(expired, 1)
        self.assertEqual(len(self.repo.pending_events()), 1)

    def test_daily_rollup(self) -> None:
        from app.database.models import Action, ActivityKind, HealthCheck

        session = self.repo.start_session("logon")
        self.repo.add_active_seconds(session.id, 8 * 3600 + 42 * 60)

        reminder = self._reminder()
        for index in range(10):
            event_id = self.repo.record_fired(reminder)
            self.repo.respond_to_event(
                event_id, Action.DONE if index < 6 else Action.IGNORED
            )
        for _ in range(6):
            self.repo.log_activity(ActivityKind.BREAK)
        for _ in range(5):
            self.repo.log_activity(ActivityKind.WATER)
        for _ in range(12):
            self.repo.log_activity(ActivityKind.EYE_BREAK)
        for _ in range(8):
            self.repo.log_activity(ActivityKind.POSTURE_CHECK)
        self.repo.save_health_check(HealthCheck(medication="yes", energy=3))

        stats = self.repo.recompute_day()
        self.assertEqual(stats.usage_label, "8h 42m")
        self.assertEqual(stats.breaks_taken, 6)
        self.assertEqual(stats.water_glasses, 5)
        self.assertEqual(stats.eye_breaks, 12)
        self.assertEqual(stats.posture_checks, 8)
        self.assertEqual(stats.medication_status, "yes")
        self.assertEqual(stats.reminders_completed, 6)
        self.assertEqual(stats.reminders_ignored, 4)
        self.assertAlmostEqual(stats.compliance, 0.6)

        # Cached rollup must match a fresh recomputation.
        self.assertEqual(self.repo.get_daily_stats().health_score, stats.health_score)

    def test_undo_activity(self) -> None:
        from app.database.models import ActivityKind

        self.repo.log_activity(ActivityKind.WATER)
        self.repo.log_activity(ActivityKind.WATER)
        self.assertTrue(self.repo.undo_last_activity(ActivityKind.WATER))
        self.assertEqual(self.repo.activity_count(ActivityKind.WATER), 1)

    def test_medication_yes_wins_over_later_answer(self) -> None:
        from app.database.models import HealthCheck

        self.repo.save_health_check(HealthCheck(medication="yes"))
        self.repo.save_health_check(HealthCheck(medication="later"))
        self.assertEqual(self.repo.medication_status(), "yes")

    def test_stale_sessions_are_closed(self) -> None:
        old = (datetime.now() - timedelta(hours=20)).strftime("%Y-%m-%d %H:%M:%S")
        self.db.execute(
            "INSERT INTO work_sessions (started_at, source, day) VALUES (?, 'logon', ?)",
            (old, old[:10]),
        )
        self.repo.close_stale_sessions(max_hours=16)
        self.assertIsNone(self.repo.open_session())


# ---------------------------------------------------------------------------
class TestScoring(unittest.TestCase):
    def _stats(self, **kwargs):
        from app.database.models import DailyStats

        defaults = dict(
            day="2026-08-16", usage_seconds=8 * 3600, breaks_taken=8,
            reminders_fired=10, reminders_completed=10, water_glasses=8,
            eye_breaks=24, posture_checks=4, medication_status="yes",
        )
        defaults.update(kwargs)
        return DailyStats(**defaults)

    def test_perfect_day(self) -> None:
        from app.health.scoring import compute_health_score, grade

        score = compute_health_score(self._stats())
        self.assertEqual(score, 100)
        self.assertEqual(grade(score), "Excellent")

    def test_worst_day(self) -> None:
        from app.health.scoring import compute_health_score

        score = compute_health_score(self._stats(
            breaks_taken=0, reminders_completed=0, water_glasses=0,
            eye_breaks=0, posture_checks=0, medication_status="no",
        ))
        self.assertEqual(score, 0)

    def test_short_day_ignores_inapplicable_components(self) -> None:
        """A ten-minute session must not be punished for missing 8 glasses."""
        from app.health.scoring import compute_health_score, score_breakdown

        stats = self._stats(
            usage_seconds=600, breaks_taken=0, reminders_fired=0,
            reminders_completed=0, water_glasses=0, eye_breaks=0,
            posture_checks=0, medication_status="yes",
        )
        applicable = [c.key for c in score_breakdown(stats) if c.applicable]
        self.assertEqual(applicable, ["medication"])
        self.assertEqual(compute_health_score(stats), 100)

    def test_overwork_penalty(self) -> None:
        from app.health.scoring import compute_health_score, overwork_penalty

        self.assertEqual(overwork_penalty(10 * 3600), 0)
        self.assertGreater(overwork_penalty(14 * 3600), 0)
        self.assertLessEqual(overwork_penalty(24 * 3600), 10)

        long_day = self._stats(usage_seconds=14 * 3600, eye_breaks=42,
                               breaks_taken=14, posture_checks=7)
        self.assertLess(compute_health_score(long_day), 100)

    def test_score_is_always_in_range(self) -> None:
        from app.health.scoring import compute_health_score

        for usage in (0, 3600, 8 * 3600, 20 * 3600):
            for completed in (0, 5, 10, 50):
                score = compute_health_score(
                    self._stats(usage_seconds=usage, reminders_completed=completed)
                )
                self.assertGreaterEqual(score, 0)
                self.assertLessEqual(score, 100)

    def test_weekly_recommendations_flag_long_days(self) -> None:
        from app.health.scoring import weekly_recommendations

        week = [self._stats(usage_seconds=12 * 3600, reminders_completed=2,
                            reminders_fired=20, breaks_taken=1) for _ in range(5)]
        tips = " ".join(weekly_recommendations(week))
        self.assertIn("hours per day", tips)
        self.assertIn("compliance", tips.lower())


# ---------------------------------------------------------------------------
class TestSettings(GuardianTestCase):
    def test_defaults_and_coercion(self) -> None:
        self.assertEqual(self.settings.get_int("default_interval_minutes"), 50)
        self.assertTrue(self.settings.get_bool("notifications_enabled"))

        self.settings.set("default_interval_minutes", "75")
        self.assertEqual(self.settings.get_int("default_interval_minutes"), 75)

        # Out-of-range values are clamped to the declared bounds.
        self.settings.set("default_interval_minutes", 9999)
        self.assertEqual(self.settings.get_int("default_interval_minutes"), 240)

        self.settings.set("notifications_enabled", "0")
        self.assertFalse(self.settings.get_bool("notifications_enabled"))

    def test_persistence_across_instances(self) -> None:
        from app.settings.manager import SettingsManager

        self.settings.set("theme", "light")
        self.assertFalse(SettingsManager(self.repo).is_dark())

    def test_quiet_hours_wrap_past_midnight(self) -> None:
        self.settings.set("quiet_hours_enabled", True)
        self.settings.set("quiet_start", "23:00")
        self.settings.set("quiet_end", "07:00")

        for hour, expected in ((23, True), (2, True), (6, True), (7, False),
                               (12, False), (22, False)):
            with self.subTest(hour=hour):
                self.assertEqual(
                    self.settings.in_quiet_hours(datetime(2026, 8, 16, hour, 30)), expected
                )

    def test_high_priority_pierces_quiet_hours(self) -> None:
        self.settings.set("quiet_hours_enabled", True)
        night = datetime(2026, 8, 16, 2, 0)
        self.assertFalse(self.settings.reminders_allowed(night, "low"))
        self.assertTrue(self.settings.reminders_allowed(night, "high"))

    def test_work_hours_gate(self) -> None:
        self.settings.set("respect_work_hours", True)
        self.settings.set("work_start", "09:00")
        self.settings.set("work_end", "17:00")
        self.settings.set("work_days", "0,1,2,3,4")
        self.settings.set("quiet_hours_enabled", False)

        monday_noon = datetime(2026, 8, 17, 12, 0)     # Monday
        saturday_noon = datetime(2026, 8, 15, 12, 0)   # Saturday
        self.assertTrue(self.settings.reminders_allowed(monday_noon))
        self.assertFalse(self.settings.reminders_allowed(saturday_noon))

    def test_listeners_fire_once_per_change(self) -> None:
        seen = []
        self.settings.subscribe(lambda key, value: seen.append((key, value)))
        self.settings.set("snooze_minutes", 15)
        self.settings.set("snooze_minutes", 15)  # unchanged - must not notify
        self.assertEqual(seen, [("snooze_minutes", 15)])


# ---------------------------------------------------------------------------
class FakeScheduler:
    """Records jobs instead of running them, and fires them on demand."""

    def __init__(self) -> None:
        self.jobs = {}
        self.cancelled = []

    def schedule_once(self, job_id, run_at, func, args=(), kwargs=None, name=None) -> None:
        self.jobs[job_id] = (func, args, kwargs or {}, run_at)

    def schedule_interval(self, job_id, minutes, func, args=(), kwargs=None,
                          start_at=None, name=None) -> None:
        self.jobs[job_id] = (func, args, kwargs or {}, start_at)

    def cancel(self, job_id) -> None:
        self.cancelled.append(job_id)
        self.jobs.pop(job_id, None)

    def cancel_prefix(self, prefix) -> None:
        for job_id in [job for job in self.jobs if job.startswith(prefix)]:
            self.cancel(job_id)

    def schedule_cron(self, job_id, hour, minute, func, args=(), kwargs=None,
                      day_of_week=None, name=None) -> None:
        self.jobs[job_id] = (func, args, kwargs or {}, (hour, minute, day_of_week))

    def has_job(self, job_id) -> bool:
        return job_id in self.jobs

    def ensure_deferred_retry(self, func, seconds=60) -> None:
        self.jobs["deferred-retry"] = (func, (), {}, None)

    def fire(self, job_id):
        func, args, kwargs, _ = self.jobs.pop(job_id)
        return func(*args, **kwargs)


class TestNotificationPolicy(GuardianTestCase):
    def setUp(self) -> None:
        super().setUp()
        from app.notifications.manager import NotificationManager

        self.scheduler = FakeScheduler()
        self.shown = []
        self.notifier = NotificationManager(self.repo, self.settings, self.scheduler)
        self.notifier.set_presenter(self.shown.append)
        # Keep the tests off the real desktop / audio APIs.
        self.notifier.toast.available = False
        self.settings.set("suppress_when_fullscreen", False)
        self.settings.set("notification_sound", False)

    def _reminder(self, **kwargs):
        from app.database.models import Reminder

        defaults = dict(title="Stand up", body="Move", category="movement",
                        interval_minutes=50)
        defaults.update(kwargs)
        reminder = Reminder(**defaults)
        reminder.id = self.repo.create_reminder(reminder)
        return reminder

    def test_notify_records_and_presents(self) -> None:
        payload = self.notifier.notify(self._reminder())
        self.assertIsNotNone(payload)
        self.assertEqual(len(self.shown), 1)
        self.assertEqual(self.repo.get_event(payload.event_id).action, "pending")

    def test_done_credits_the_right_activity(self) -> None:
        from app.database.models import ActivityKind

        payload = self.notifier.notify(self._reminder(category="hydration"))
        self.notifier.respond(payload.event_id, "done")
        self.assertEqual(self.repo.activity_count(ActivityKind.WATER), 1)
        self.assertEqual(self.repo.get_event(payload.event_id).action, "done")

    def test_skip_suppresses_the_rest_of_the_day(self) -> None:
        reminder = self._reminder()
        payload = self.notifier.notify(reminder)
        self.notifier.respond(payload.event_id, "skip")
        self.assertIsNone(self.notifier.notify(reminder))

    def test_snooze_reschedules(self) -> None:
        self.settings.set("snooze_minutes", 10)
        payload = self.notifier.notify(self._reminder())
        before = datetime.now()
        self.notifier.respond(payload.event_id, "snooze")

        job = self.scheduler.jobs.get(f"snooze-{payload.event_id}")
        self.assertIsNotNone(job)
        delay = (job[3] - before).total_seconds()
        self.assertGreater(delay, 9 * 60)
        self.assertLess(delay, 11 * 60)

    def test_escalation_raises_priority(self) -> None:
        self.settings.set("escalation_enabled", True)
        self.settings.set("max_escalations", 2)

        payload = self.notifier.notify(self._reminder())
        self.assertEqual(payload.priority, "low")

        self.scheduler.fire(f"escalate-{payload.event_id}")
        self.assertEqual(len(self.shown), 2)
        second = self.shown[1]
        self.assertEqual(second.priority, "medium")
        self.assertEqual(second.level, 1)
        self.assertIn("stand up", second.message.lower())
        self.assertEqual(self.repo.get_event(payload.event_id).action, "ignored")

        self.scheduler.fire(f"escalate-{second.event_id}")
        self.assertEqual(self.shown[2].priority, "high")
        self.assertEqual(self.shown[2].level, 2)

        # Level 2 is the configured maximum - no further follow-up is queued.
        self.assertNotIn(f"escalate-{self.shown[2].event_id}", self.scheduler.jobs)

    def test_answered_reminder_never_escalates(self) -> None:
        payload = self.notifier.notify(self._reminder())
        self.notifier.respond(payload.event_id, "done")
        self.assertIn(f"escalate-{payload.event_id}", self.scheduler.cancelled)

    def test_quiet_hours_block_low_priority(self) -> None:
        import app.notifications.manager as manager_module

        real_datetime = manager_module.datetime

        class FrozenNight(real_datetime):
            @classmethod
            def now(cls, tz=None):
                return real_datetime(2026, 8, 16, 2, 0)

        self.settings.set("quiet_hours_enabled", True)
        manager_module.datetime = FrozenNight
        try:
            self.assertIsNone(self.notifier.notify(self._reminder()))
            self.assertIsNotNone(self.notifier.notify(self._reminder(priority="high")))
        finally:
            manager_module.datetime = real_datetime

    def test_hourly_budget_caps_low_priority(self) -> None:
        self.settings.set("max_notifications_per_hour", 3)
        reminder = self._reminder()
        delivered = [self.notifier.notify(reminder) for _ in range(6)]
        self.assertEqual(sum(1 for item in delivered if item is not None), 3)
        # High priority is never rate limited.
        self.assertIsNotNone(self.notifier.notify(self._reminder(priority="high")))

    def test_disabled_reminder_is_not_delivered(self) -> None:
        self.assertIsNone(self.notifier.notify(self._reminder(enabled=False)))

    def test_fullscreen_holds_then_delivers(self) -> None:
        import app.notifications.manager as manager_module

        self.settings.set("suppress_when_fullscreen", True)
        original = manager_module.should_suppress_popup

        manager_module.should_suppress_popup = lambda: True
        try:
            self.notifier.notify(self._reminder())
            self.assertEqual(len(self.shown), 0)
            self.assertEqual(self.notifier.deferred_count(), 1)
        finally:
            manager_module.should_suppress_popup = original

        self.assertEqual(self.notifier.flush_deferred(), 1)
        self.assertEqual(len(self.shown), 1)
        self.assertEqual(self.notifier.deferred_count(), 0)

    def test_expired_event_is_recorded_as_ignored(self) -> None:
        payload = self.notifier.notify(self._reminder())
        self.scheduler.fire(f"expire-{payload.event_id}")
        self.assertEqual(self.repo.get_event(payload.event_id).action, "ignored")


# ---------------------------------------------------------------------------
class TestReminderScheduling(GuardianTestCase):
    """The scheduler is a projection of the reminders table."""

    def setUp(self) -> None:
        super().setUp()
        from app.notifications.manager import NotificationManager
        from app.scheduler.jobs import ReminderScheduler

        self.scheduler = FakeScheduler()
        self.shown = []
        self.notifier = NotificationManager(self.repo, self.settings, self.scheduler)
        self.notifier.set_presenter(self.shown.append)
        self.notifier.toast.available = False
        self.settings.set("suppress_when_fullscreen", False)
        self.settings.set("notification_sound", False)
        self.settings.set("quiet_hours_enabled", False)

        self.reminder_scheduler = ReminderScheduler(
            self.scheduler, self.repo, self.settings, self.notifier, tracker=None
        )

    def test_sync_schedules_only_enabled_reminders(self) -> None:
        from app.health.library import seed_builtin_reminders

        seed_builtin_reminders(self.repo)
        enabled = self.repo.list_reminders(enabled_only=True)
        self.assertEqual(self.reminder_scheduler.sync(), len(enabled))

        job_ids = {job for job in self.scheduler.jobs if job.startswith("reminder-")}
        self.assertEqual(len(job_ids), len(enabled))
        for reminder in enabled:
            self.assertIn(f"reminder-{reminder.id}", job_ids)

    def test_sync_replaces_rather_than_accumulates(self) -> None:
        from app.health.library import seed_builtin_reminders

        seed_builtin_reminders(self.repo)
        first = self.reminder_scheduler.sync()
        removed = self.repo.list_reminders(enabled_only=True)[0]
        self.repo.set_reminder_enabled(removed.id, False)

        self.assertEqual(self.reminder_scheduler.sync(), first - 1)
        self.assertNotIn(f"reminder-{removed.id}", self.scheduler.jobs)

    def test_interval_jobs_are_anchored_to_the_session_start(self) -> None:
        """Unlock at 09:00 with a 50-minute reminder must fire at 09:50."""
        from app.database.models import Kind, Reminder

        reminder_id = self.repo.create_reminder(
            Reminder(title="Move", kind=Kind.INTERVAL, interval_minutes=50)
        )
        anchor = datetime(2026, 8, 16, 9, 0)
        self.reminder_scheduler.sync(anchor=anchor)

        _, _, _, start_at = self.scheduler.jobs[f"reminder-{reminder_id}"]
        self.assertEqual(start_at, datetime(2026, 8, 16, 9, 50))

    def test_fire_reloads_the_reminder_so_edits_apply(self) -> None:
        from app.database.models import Kind, Reminder

        reminder = Reminder(title="Original", body="Old text", kind=Kind.INTERVAL,
                            interval_minutes=50)
        reminder.id = self.repo.create_reminder(reminder)

        reminder.body = "New text"
        self.repo.update_reminder(reminder)

        self.reminder_scheduler.fire(reminder.id)
        self.assertEqual(self.shown[0].message, "New text")

    def test_fire_skips_a_disabled_reminder_and_drops_the_job(self) -> None:
        from app.database.models import Kind, Reminder

        reminder_id = self.repo.create_reminder(
            Reminder(title="Move", kind=Kind.INTERVAL, interval_minutes=50, enabled=False)
        )
        self.reminder_scheduler.fire(reminder_id)
        self.assertEqual(self.shown, [])
        self.assertIn(f"reminder-{reminder_id}", self.scheduler.cancelled)

    def test_interval_reminders_wait_for_an_active_session(self) -> None:
        from app.database.models import Kind, Reminder
        from app.health.session import WorkSessionTracker

        tracker = WorkSessionTracker(self.repo)
        self.reminder_scheduler.tracker = tracker

        reminder_id = self.repo.create_reminder(
            Reminder(title="Move", kind=Kind.INTERVAL, interval_minutes=50)
        )
        self.reminder_scheduler.fire(reminder_id)
        self.assertEqual(self.shown, [], "fired while the user was away")

        tracker.begin_session("test")
        self.reminder_scheduler.fire(reminder_id)
        self.assertEqual(len(self.shown), 1)

    def test_once_reminders_disable_themselves_after_firing(self) -> None:
        from app.database.models import Kind, Reminder, RepeatType

        reminder_id = self.repo.create_reminder(
            Reminder(title="One off", kind=Kind.FIXED, time="09:00",
                     repeat_type=RepeatType.ONCE)
        )
        self.reminder_scheduler.fire(reminder_id)
        self.assertEqual(len(self.shown), 1)
        self.assertFalse(self.repo.get_reminder(reminder_id).enabled)

    def test_fixed_reminder_without_a_time_is_skipped(self) -> None:
        from app.database.models import Kind, Reminder

        self.repo.create_reminder(Reminder(title="Broken", kind=Kind.FIXED, time=None))
        self.assertEqual(self.reminder_scheduler.sync(), 0)

    def test_break_restarts_movement_timers_only(self) -> None:
        from app.database.models import Category, Kind, Reminder

        movement = self.repo.create_reminder(
            Reminder(title="Move", kind=Kind.INTERVAL, interval_minutes=50,
                     category=Category.MOVEMENT)
        )
        eyes = self.repo.create_reminder(
            Reminder(title="Eyes", kind=Kind.INTERVAL, interval_minutes=20,
                     category=Category.EYES)
        )
        self.reminder_scheduler.sync(anchor=datetime(2026, 8, 16, 9, 0))
        before_eyes = self.scheduler.jobs[f"reminder-{eyes}"][3]

        self.reminder_scheduler.on_break_taken()
        after_movement = self.scheduler.jobs[f"reminder-{movement}"][3]

        self.assertEqual(self.scheduler.jobs[f"reminder-{eyes}"][3], before_eyes)
        self.assertGreater(after_movement, datetime(2026, 8, 16, 9, 50))


# ---------------------------------------------------------------------------
class TestSessionTracker(GuardianTestCase):
    def setUp(self) -> None:
        super().setUp()
        import app.health.session as session_module

        self.session_module = session_module
        self._real_idle = session_module.get_idle_seconds
        self.idle_value = 0.0
        session_module.get_idle_seconds = lambda: self.idle_value

        from app.health.session import WorkSessionTracker

        self.tracker = WorkSessionTracker(
            self.repo, poll_seconds=10, idle_threshold_seconds=300, break_seconds=180
        )

    def tearDown(self) -> None:
        self.session_module.get_idle_seconds = self._real_idle
        super().tearDown()

    def test_active_time_accumulates(self) -> None:
        self.tracker.begin_session("test")
        for _ in range(6):
            self.tracker._tick(10)
        self.tracker.flush()
        self.assertEqual(self.repo.usage_seconds(), 60)
        self.assertEqual(self.tracker.state.continuous_seconds, 60)

    def test_idle_ends_the_session(self) -> None:
        self.tracker.begin_session("test")
        self.tracker._tick(10)
        self.assertTrue(self.tracker.state.active)

        self.idle_value = 400
        self.tracker._tick(10)
        self.assertFalse(self.tracker.state.active)
        self.assertIsNone(self.repo.open_session())

    def test_returning_after_a_long_absence_logs_a_break(self) -> None:
        from app.database.models import ActivityKind

        self.tracker.begin_session("test")
        self.tracker._tick(10)

        self.idle_value = 400
        self.tracker._tick(10)
        self.idle_value = 900          # ten more minutes away from the desk
        self.tracker._tick(10)

        self.idle_value = 0.0          # back at the keyboard
        self.tracker._tick(10)

        self.assertEqual(self.repo.activity_count(ActivityKind.BREAK), 1)
        self.assertTrue(self.tracker.state.active)
        self.assertEqual(self.tracker.state.continuous_seconds, 10)

    def test_absence_shorter_than_the_break_threshold_is_not_credited(self) -> None:
        """A user who wants only 10-minute absences to count as breaks."""
        from app.database.models import ActivityKind
        from app.health.session import WorkSessionTracker

        tracker = WorkSessionTracker(
            self.repo, poll_seconds=10, idle_threshold_seconds=300, break_seconds=600
        )
        tracker.begin_session("test")

        self.idle_value = 360          # away for six minutes - session ends...
        tracker._tick(10)
        self.idle_value = 0.0
        tracker._tick(10)
        self.assertEqual(self.repo.activity_count(ActivityKind.BREAK), 0)

        self.idle_value = 900          # ...fifteen minutes does count
        tracker._tick(10)
        self.idle_value = 0.0
        tracker._tick(10)
        self.assertEqual(self.repo.activity_count(ActivityKind.BREAK), 1)

    def test_lock_and_unlock_events(self) -> None:
        from app.utils.win_integration import EVENT_LOCK, EVENT_UNLOCK

        events = []
        self.tracker.add_listener(lambda event, payload: events.append(event))

        self.tracker.handle_system_event(EVENT_UNLOCK)
        self.assertTrue(self.tracker.state.active)
        self.assertIn("session_started", events)
        self.assertIn("startup_check_due", events)

        self.tracker.handle_system_event(EVENT_LOCK)
        self.assertFalse(self.tracker.state.active)
        self.assertIn("session_ended", events)

    def test_health_check_cooldown_suppresses_the_second_prompt(self) -> None:
        from app.database.models import HealthCheck
        from app.utils.win_integration import EVENT_LOCK, EVENT_UNLOCK

        self.repo.save_health_check(HealthCheck(medication="yes"))
        events = []
        self.tracker.add_listener(lambda event, payload: events.append(event))

        self.tracker.handle_system_event(EVENT_LOCK)
        self.tracker.handle_system_event(EVENT_UNLOCK)
        self.assertNotIn("startup_check_due", events)


# ---------------------------------------------------------------------------
class TestAssistant(GuardianTestCase):
    def setUp(self) -> None:
        super().setUp()
        from app.health.assistant import HealthAssistant

        self.assistant = HealthAssistant(self.repo)

    def test_topic_match(self) -> None:
        answer = self.assistant.ask("I have neck pain")
        self.assertIn("neck_spine", answer.topic_keys)
        self.assertIn("monitor at eye level", answer.text.lower())
        self.assertFalse(answer.urgent)

    def test_wrist_symptoms(self) -> None:
        answer = self.assistant.ask("my fingers tingle when I use the mouse a lot")
        self.assertEqual(answer.topic, "wrists")

    def test_red_flags_are_escalated(self) -> None:
        for question in ("I have chest pain", "sudden vision loss", "my calf pain is bad"):
            with self.subTest(question=question):
                answer = self.assistant.ask(question)
                self.assertTrue(answer.urgent)
                self.assertIn("doctor", answer.text.lower())

    def test_status_report_uses_local_data(self) -> None:
        from app.database.models import ActivityKind

        session = self.repo.start_session()
        self.repo.add_active_seconds(session.id, 4 * 3600)
        self.repo.log_activity(ActivityKind.WATER)

        answer = self.assistant.ask("how am i doing today?")
        self.assertIn("4h 00m", answer.text)
        self.assertIn("Health score", answer.text)

    def test_unknown_question_is_handled_gracefully(self) -> None:
        answer = self.assistant.ask("what is the airspeed velocity of a swallow")
        self.assertIn("could not match", answer.text.lower())

    def test_history_is_recorded(self) -> None:
        self.assistant.ask("I have neck pain")
        history = self.repo.assistant_history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["question"], "I have neck pain")


# ---------------------------------------------------------------------------
class TestKnowledgeBase(unittest.TestCase):
    def test_every_topic_is_complete(self) -> None:
        from app.health.knowledge import TOPICS

        self.assertGreaterEqual(len(TOPICS), 6)
        for topic in TOPICS:
            with self.subTest(topic=topic.key):
                self.assertTrue(topic.summary)
                self.assertTrue(topic.warnings)
                self.assertTrue(topic.recommendations)
                self.assertTrue(topic.keywords)

    def test_reminder_categories_map_to_topics(self) -> None:
        from app.health.knowledge import topic_for_category
        from app.health.library import BUILTIN_REMINDERS

        for reminder in BUILTIN_REMINDERS:
            with self.subTest(slug=reminder.slug):
                self.assertIsNotNone(topic_for_category(reminder.category))


# ---------------------------------------------------------------------------
class TestWindowsIntegration(unittest.TestCase):
    """These must degrade quietly when the app runs off Windows."""

    def test_helpers_do_not_raise(self) -> None:
        from app.utils import win_integration as win

        self.assertIsInstance(win.get_idle_seconds(), float)
        self.assertIsInstance(win.is_fullscreen_app_active(), bool)
        self.assertIsInstance(win.should_suppress_popup(), bool)
        self.assertIsInstance(win.is_run_at_startup(), bool)
        self.assertFalse(win.SessionMonitor(lambda event: None).supported
                         and not win.IS_WINDOWS)

    def test_startup_registration_is_a_noop_off_windows(self) -> None:
        from app.utils import win_integration as win

        if not win.IS_WINDOWS:
            self.assertFalse(win.set_run_at_startup(True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
