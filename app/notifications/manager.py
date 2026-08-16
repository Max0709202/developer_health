"""Smart notification delivery.

Responsibilities
----------------
* decide whether a reminder may be shown right now (quiet hours, work hours,
  full-screen apps, hourly budget)
* record every fired reminder and every user response in SQLite
* escalate LOW -> MEDIUM -> HIGH when a reminder is ignored
* hold reminders back instead of dropping them when the user is presenting,
  and deliver them once the screen is free again

Nothing here touches Qt, so the whole policy layer is unit-testable.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Deque, Dict, List, Optional

from app.database.models import Action, ActivityKind, Category, Priority, Reminder
from app.health.library import escalation_messages
from app.notifications import sound as sound_module
from app.notifications.toast import create_toast_backend
from app.utils.logging_setup import get_logger
from app.utils.win_integration import should_suppress_popup

log = get_logger("notify")

# Category -> activity credited when the user presses "Done".
DONE_CREDITS = {
    Category.MOVEMENT: ActivityKind.BREAK,
    Category.CIRCULATION: ActivityKind.BREAK,
    Category.EYES: ActivityKind.EYE_BREAK,
    Category.POSTURE: ActivityKind.POSTURE_CHECK,
    Category.HYDRATION: ActivityKind.WATER,
    Category.WRISTS: ActivityKind.STRETCH,
    Category.NUTRITION: ActivityKind.WALK,
}

ACTION_DONE = "done"
ACTION_SNOOZE = "snooze"
ACTION_SKIP = "skip"
ACTION_OPEN = "open"


@dataclass
class NotificationPayload:
    """Everything the UI needs to render one reminder."""

    event_id: int
    reminder: Reminder
    title: str
    message: str
    priority: str = Priority.LOW
    level: int = 0
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def is_escalation(self) -> bool:
        return self.level > 0


class NotificationManager:
    """Applies notification policy and routes reminders to the UI."""

    def __init__(self, repo, settings, scheduler=None, tracker=None) -> None:
        self.repo = repo
        self.settings = settings
        self.scheduler = scheduler
        self.tracker = tracker

        self.toast = create_toast_backend()
        self._presenter: Optional[Callable[[NotificationPayload], None]] = None
        self._lock = threading.RLock()
        self._recent: Deque[datetime] = deque(maxlen=64)
        self._deferred: List[NotificationPayload] = []
        self._active: Dict[int, NotificationPayload] = {}

    # -- wiring -------------------------------------------------------------
    def set_presenter(self, presenter: Callable[[NotificationPayload], None]) -> None:
        """Register the GUI callback that displays the in-app card."""
        self._presenter = presenter

    def attach_scheduler(self, scheduler) -> None:
        self.scheduler = scheduler

    def attach_tracker(self, tracker) -> None:
        self.tracker = tracker

    # =======================================================================
    # Delivery
    # =======================================================================
    def notify(self, reminder: Reminder, level: int = 0) -> Optional[NotificationPayload]:
        """Fire ``reminder``.  Returns the payload if it was delivered."""
        now = datetime.now()

        if not reminder.enabled:
            return None
        if reminder.id and self.repo.skipped_today(reminder.id):
            log.debug("%s was skipped for today", reminder.title)
            return None
        if not self.settings.reminders_allowed(now, reminder.priority):
            log.info("Suppressed %r (quiet hours / schedule)", reminder.title)
            return None
        if not self._within_budget(now, reminder.priority):
            log.info("Suppressed %r (hourly notification budget reached)", reminder.title)
            return None

        event_id = self.repo.record_fired(reminder, when=now)
        payload = NotificationPayload(
            event_id=event_id,
            reminder=reminder,
            title=reminder.title,
            message=reminder.notification_text(),
            priority=reminder.priority,
            level=level,
        )
        self._deliver(payload)
        self._schedule_followups(payload)
        return payload

    def _deliver(self, payload: NotificationPayload) -> None:
        """Show a payload now, or hold it if the screen is busy."""
        if self.settings.get_bool("suppress_when_fullscreen") and should_suppress_popup():
            if payload.priority != Priority.HIGH:
                with self._lock:
                    self._deferred.append(payload)
                log.info("Holding %r until the full-screen app is closed", payload.title)
                self._ensure_deferred_retry()
                return

        with self._lock:
            self._recent.append(datetime.now())
            self._active[payload.event_id] = payload

        style = str(self.settings.get("notification_style", "popup"))
        shown = False

        if style in ("toast", "both"):
            shown = self.toast.show(
                payload.title,
                payload.message,
                buttons=[(f"{ACTION_DONE}:{payload.event_id}", "Done"),
                         (f"{ACTION_SNOOZE}:{payload.event_id}", "Snooze")],
                on_action=lambda argument: self._on_toast_action(payload.event_id, argument),
                priority=payload.priority,
            )

        if style in ("popup", "both") or not shown:
            if self._presenter is not None:
                try:
                    self._presenter(payload)
                    shown = True
                except Exception:
                    log.exception("Presenter failed for %r", payload.title)

        sound_module.play(payload.priority, self.settings.get_bool("notification_sound"))
        log.info(
            "Delivered %r (priority=%s level=%s shown=%s)",
            payload.title, payload.priority, payload.level, shown,
        )

    def _on_toast_action(self, event_id: int, argument: str) -> None:
        action = (argument or "").split(":")[0]
        if action in (ACTION_DONE, ACTION_SNOOZE, ACTION_SKIP):
            self.respond(event_id, action)

    # -- notification budget ------------------------------------------------
    def _within_budget(self, now: datetime, priority: str) -> bool:
        if priority == Priority.HIGH:
            return True  # health warnings are never rate limited
        budget = self.settings.get_int("max_notifications_per_hour", 6)
        cutoff = now - timedelta(hours=1)
        with self._lock:
            recent = [stamp for stamp in self._recent if stamp >= cutoff]
        return len(recent) < budget

    # -- deferred (full-screen) queue ---------------------------------------
    def _ensure_deferred_retry(self) -> None:
        if self.scheduler is None:
            return
        self.scheduler.ensure_deferred_retry(self.flush_deferred)

    def flush_deferred(self) -> int:
        """Deliver held reminders once the screen is free.  Returns the count."""
        if should_suppress_popup():
            return 0
        with self._lock:
            pending, self._deferred = self._deferred, []
        cutoff = datetime.now() - timedelta(minutes=45)
        delivered = 0
        for payload in pending:
            if payload.created_at < cutoff:
                # Too stale to be useful - record it rather than nag late.
                self.repo.respond_to_event(payload.event_id, Action.IGNORED)
                continue
            self._deliver(payload)
            delivered += 1
        if delivered:
            log.info("Delivered %s held reminder(s)", delivered)
        return delivered

    def deferred_count(self) -> int:
        with self._lock:
            return len(self._deferred)

    # =======================================================================
    # Responses
    # =======================================================================
    def respond(self, event_id: int, action: str) -> None:
        """Record the user's answer and stop any pending escalation."""
        with self._lock:
            payload = self._active.pop(event_id, None)

        if action == ACTION_DONE:
            self.repo.respond_to_event(event_id, Action.DONE)
            self._credit_activity(payload)
        elif action == ACTION_SNOOZE:
            self.repo.respond_to_event(event_id, Action.SNOOZE)
            self._schedule_snooze(payload)
        elif action == ACTION_SKIP:
            self.repo.respond_to_event(event_id, Action.SKIP)
        else:
            self.repo.respond_to_event(event_id, Action.DISMISSED)

        self._cancel_followups(event_id)
        log.info("Event #%s -> %s", event_id, action)

    def _credit_activity(self, payload: Optional[NotificationPayload]) -> None:
        if payload is None:
            return
        kind = DONE_CREDITS.get(payload.reminder.category)
        if kind:
            self.repo.log_activity(kind, note=payload.reminder.title)
        if payload.reminder.category in (Category.MOVEMENT, Category.CIRCULATION):
            if self.tracker is not None:
                self.tracker.register_break(log_activity=False)

    def _schedule_snooze(self, payload: Optional[NotificationPayload]) -> None:
        if payload is None or self.scheduler is None:
            return
        minutes = self.settings.get_int("snooze_minutes", 10)
        self.scheduler.schedule_once(
            job_id=f"snooze-{payload.event_id}",
            run_at=datetime.now() + timedelta(minutes=minutes),
            func=self.notify,
            args=(payload.reminder,),
            kwargs={"level": payload.level},
        )
        log.info("Snoozed %r for %s minutes", payload.title, minutes)

    # =======================================================================
    # Escalation
    # =======================================================================
    def _schedule_followups(self, payload: NotificationPayload) -> None:
        if self.scheduler is None:
            return

        auto_dismiss = self.settings.get_int("auto_dismiss_minutes", 30)
        self.scheduler.schedule_once(
            job_id=f"expire-{payload.event_id}",
            run_at=datetime.now() + timedelta(minutes=auto_dismiss),
            func=self._expire_event,
            args=(payload.event_id,),
        )

        if not self.settings.get_bool("escalation_enabled"):
            return
        if not payload.reminder.escalate:
            return
        if payload.level >= self.settings.get_int("max_escalations", 2):
            return

        delay = self.settings.get_int("escalation_minutes", 10)
        self.scheduler.schedule_once(
            job_id=f"escalate-{payload.event_id}",
            run_at=datetime.now() + timedelta(minutes=delay),
            func=self._escalate,
            args=(payload.event_id,),
        )

    def _escalate(self, event_id: int) -> None:
        """Re-notify with firmer wording if the reminder is still unanswered."""
        event = self.repo.get_event(event_id)
        if event is None or event.action != Action.PENDING:
            return

        with self._lock:
            payload = self._active.get(event_id)
        if payload is None:
            return

        level = payload.level + 1
        messages = escalation_messages(payload.reminder)
        message = messages[min(level - 1, len(messages) - 1)]
        priority = Priority.MEDIUM if level == 1 else Priority.HIGH

        # The original notification is now history; close it out as ignored.
        self.repo.respond_to_event(event_id, Action.IGNORED)
        self.repo.set_event_escalation(event_id, level)
        with self._lock:
            self._active.pop(event_id, None)

        escalated = Reminder(
            id=payload.reminder.id,
            slug=payload.reminder.slug,
            title=payload.reminder.title,
            description=payload.reminder.description,
            body=f"{message}\n\n{payload.reminder.notification_text()}",
            category=payload.reminder.category,
            kind=payload.reminder.kind,
            interval_minutes=payload.reminder.interval_minutes,
            time=payload.reminder.time,
            repeat_type=payload.reminder.repeat_type,
            priority=priority,
            escalate=payload.reminder.escalate,
            enabled=True,
        )
        log.info("Escalating %r to level %s (%s)", payload.title, level, priority)
        self.notify(escalated, level=level)

    def _expire_event(self, event_id: int) -> None:
        event = self.repo.get_event(event_id)
        if event is not None and event.action == Action.PENDING:
            self.repo.respond_to_event(event_id, Action.IGNORED)
            log.info("Event #%s expired unanswered", event_id)
        with self._lock:
            self._active.pop(event_id, None)

    def _cancel_followups(self, event_id: int) -> None:
        if self.scheduler is None:
            return
        for prefix in ("escalate", "expire"):
            self.scheduler.cancel(f"{prefix}-{event_id}")

    # =======================================================================
    # Ad-hoc notifications (not tied to a stored reminder)
    # =======================================================================
    def notify_simple(self, title: str, message: str, priority: str = Priority.LOW) -> None:
        reminder = Reminder(id=0, title=title, body=message, priority=priority,
                            category=Category.GENERAL, escalate=False)
        payload = NotificationPayload(
            event_id=self.repo.record_fired(reminder),
            reminder=reminder,
            title=title,
            message=message,
            priority=priority,
        )
        self._deliver(payload)

    def active_payloads(self) -> List[NotificationPayload]:
        with self._lock:
            return list(self._active.values())
