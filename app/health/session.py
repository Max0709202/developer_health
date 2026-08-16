"""Work session detection.

A "work session" starts when the user actually begins working - a Windows
logon, a screen unlock, a resume from sleep, or simply keyboard/mouse input -
and ends when they have been idle long enough that they are clearly away.

The tracker runs on one background thread that wakes every few seconds to read
``GetLastInputInfo``.  That is a single cheap syscall, so the whole feature
costs well under 0.1% CPU.  Accumulated time is flushed to SQLite once a
minute rather than on every tick to keep disk writes minimal.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, List, Optional

from app.database.models import ActivityKind, WorkSession
from app.utils.logging_setup import get_logger
from app.utils.win_integration import (
    EVENT_LOCK,
    EVENT_LOGOFF,
    EVENT_LOGON,
    EVENT_RESUME,
    EVENT_SHUTDOWN,
    EVENT_SUSPEND,
    EVENT_UNLOCK,
    get_idle_seconds,
)

log = get_logger("session")

Listener = Callable[[str, object], None]

# Events broadcast to listeners.
SESSION_STARTED = "session_started"
SESSION_ENDED = "session_ended"
SESSION_TICK = "session_tick"
BREAK_DETECTED = "break_detected"
STARTUP_CHECK_DUE = "startup_check_due"


@dataclass
class SessionState:
    """Snapshot handed to the UI on every tick."""

    active: bool = False
    session_id: Optional[int] = None
    started_at: Optional[datetime] = None
    idle_seconds: float = 0.0
    active_seconds_today: int = 0
    continuous_seconds: int = 0
    last_break_at: Optional[datetime] = None
    paused: bool = False

    @property
    def continuous_label(self) -> str:
        hours, remainder = divmod(max(0, self.continuous_seconds), 3600)
        minutes = remainder // 60
        return f"{hours}h {minutes:02d}m" if hours else f"{minutes} min"


class WorkSessionTracker:
    """Owns the current work session and the continuous-sitting counter."""

    def __init__(
        self,
        repo,
        poll_seconds: int = 5,
        idle_threshold_seconds: int = 300,
        break_seconds: int = 180,
        flush_seconds: int = 60,
    ) -> None:
        self.repo = repo
        self.poll_seconds = poll_seconds
        self.idle_threshold = idle_threshold_seconds
        self.break_seconds = break_seconds
        self.flush_seconds = flush_seconds

        self.state = SessionState()
        self._listeners: List[Listener] = []
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._pending_seconds = 0
        self._idle_peak = 0.0
        self._seconds_since_flush = 0
        self._was_idle = False

    # -- listener plumbing --------------------------------------------------
    def add_listener(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def _emit(self, event: str, payload: object = None) -> None:
        for listener in list(self._listeners):
            try:
                listener(event, payload)
            except Exception:  # pragma: no cover - a bad listener must not stop tracking
                log.exception("Session listener failed on %s", event)

    # -- lifecycle ----------------------------------------------------------
    def start(self, source: str = "startup") -> None:
        self.repo.close_stale_sessions()
        self._restore_today()
        self.begin_session(source=source)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="dhg-session", daemon=True)
        self._thread.start()
        log.info("Work session tracker running (poll=%ss, idle=%ss)",
                 self.poll_seconds, self.idle_threshold)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self.poll_seconds + 2)
            self._thread = None
        self.end_session()
        self.flush()

    def _restore_today(self) -> None:
        """Carry today's accumulated time over an app restart."""
        self.state.active_seconds_today = self.repo.usage_seconds()

    # -- session control ----------------------------------------------------
    def begin_session(self, source: str = "activity") -> Optional[WorkSession]:
        with self._lock:
            if self.state.active:
                return None
            session = self.repo.start_session(source=source)
            self.state.active = True
            self.state.paused = False
            self.state.session_id = session.id
            self.state.started_at = datetime.now()
            self.state.continuous_seconds = 0
        log.info("Work session started via %s", source)
        self._emit(SESSION_STARTED, self.state)
        return session

    def end_session(self, reason: str = "idle") -> None:
        with self._lock:
            if not self.state.active or self.state.session_id is None:
                return
            self.flush()
            session_id = self.state.session_id
            self.state.active = False
            self.state.session_id = None
            self.state.started_at = None
        self.repo.end_session(session_id)
        log.info("Work session ended (%s)", reason)
        self._emit(SESSION_ENDED, self.state)

    def register_break(self, seconds: int = 0, log_activity: bool = True) -> None:
        """Called when the user takes (or reports) a real break."""
        with self._lock:
            self.state.continuous_seconds = 0
            self.state.last_break_at = datetime.now()
        if log_activity:
            self.repo.log_activity(ActivityKind.BREAK, note=f"{seconds}s away" if seconds else "")
        self._emit(BREAK_DETECTED, self.state)

    # -- Windows session events --------------------------------------------
    def handle_system_event(self, event: str) -> None:
        """Wire this to :class:`SessionMonitor`."""
        if event in (EVENT_UNLOCK, EVENT_LOGON, EVENT_RESUME):
            self.begin_session(source=event)
            if not self.repo.had_health_check_recently(minutes=self._recheck_minutes()):
                self._emit(STARTUP_CHECK_DUE, event)
        elif event in (EVENT_LOCK, EVENT_SUSPEND, EVENT_LOGOFF, EVENT_SHUTDOWN):
            self.end_session(reason=event)
            self.state.paused = True

    def _recheck_minutes(self) -> int:
        try:
            return int(self.repo.get_setting("health_check_cooldown_minutes", "180") or 180)
        except (TypeError, ValueError):
            return 180

    # -- polling loop -------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.wait(self.poll_seconds):
            try:
                self._tick(self.poll_seconds)
            except Exception:  # pragma: no cover - the tracker must never die
                log.exception("Session tick failed")

    def _tick(self, elapsed: int) -> None:
        idle = get_idle_seconds()
        self.state.idle_seconds = idle
        is_idle = idle >= self.idle_threshold

        with self._lock:
            if is_idle:
                if not self._was_idle:
                    log.debug("User went idle (%.0fs)", idle)
                # Idle time reported by Windows grows monotonically until the
                # next input, so its peak is exactly how long the user was away.
                self._idle_peak = max(self._idle_peak, idle)
                self._was_idle = True
                if self.state.active:
                    self.end_session(reason="idle")
            else:
                if self._was_idle:
                    away = self._idle_peak
                    self._was_idle = False
                    self._idle_peak = 0.0
                    if away >= self.break_seconds:
                        self.register_break(seconds=int(away))
                        log.info("Detected a %.0f-minute break away from the machine", away / 60)
                if not self.state.active:
                    self.begin_session(source="activity")
                self._pending_seconds += elapsed
                self.state.active_seconds_today += elapsed
                self.state.continuous_seconds += elapsed

            self._seconds_since_flush += elapsed
            if self._seconds_since_flush >= self.flush_seconds:
                self.flush()

        self._emit(SESSION_TICK, self.state)

    def flush(self) -> None:
        """Persist accumulated active/idle seconds."""
        with self._lock:
            seconds = self._pending_seconds
            session_id = self.state.session_id
            self._seconds_since_flush = 0
            self._pending_seconds = 0
            if session_id is None or seconds <= 0:
                return
        try:
            self.repo.add_active_seconds(session_id, seconds)
        except Exception:
            log.exception("Could not flush session time")

    # -- helpers used by the UI --------------------------------------------
    def next_reminder_eta(self, minutes: int) -> Optional[datetime]:
        from datetime import timedelta

        if not self.state.started_at:
            return None
        return self.state.started_at + timedelta(minutes=minutes)

    def snapshot(self) -> SessionState:
        with self._lock:
            return SessionState(**vars(self.state))
