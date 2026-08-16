"""Typed access to user preferences.

Values live in the ``settings`` table as strings; this class handles coercion,
validation against :mod:`app.settings.defaults`, caching and change
notification.  Reads are served from an in-memory cache so the scheduler can
consult preferences on every tick without touching the disk.
"""

from __future__ import annotations

import threading
from datetime import date, datetime, time as dtime
from typing import Any, Callable, Dict, List, Optional

from app.settings.defaults import BOOL, DEFAULTS, INT, SETTINGS_BY_KEY, SettingSpec
from app.utils.logging_setup import get_logger

log = get_logger("settings")

ChangeListener = Callable[[str, Any], None]


def _parse_time(value: Any, fallback: dtime = dtime(0, 0)) -> dtime:
    if isinstance(value, dtime):
        return value
    try:
        hour, minute = str(value).split(":")[:2]
        return dtime(int(hour) % 24, int(minute) % 60)
    except (ValueError, TypeError):
        return fallback


class SettingsManager:
    def __init__(self, repo) -> None:
        self.repo = repo
        self._lock = threading.RLock()
        self._cache: Dict[str, Any] = {}
        self._listeners: List[ChangeListener] = []
        self.reload()

    # -- cache --------------------------------------------------------------
    def reload(self) -> None:
        with self._lock:
            stored = self.repo.all_settings()
            self._cache = {key: self._coerce(key, stored.get(key, default))
                           for key, default in DEFAULTS.items()}
            # Preserve keys written by other components (e.g. internal markers).
            for key, value in stored.items():
                self._cache.setdefault(key, value)

    def _coerce(self, key: str, value: Any) -> Any:
        spec: Optional[SettingSpec] = SETTINGS_BY_KEY.get(key)
        if spec is None:
            return value
        if spec.type == BOOL:
            if isinstance(value, bool):
                return value
            return str(value).strip().lower() in ("1", "true", "yes", "on")
        if spec.type == INT:
            try:
                number = int(value)
            except (TypeError, ValueError):
                number = int(spec.default)
            if spec.minimum is not None:
                number = max(spec.minimum, number)
            if spec.maximum is not None:
                number = min(spec.maximum, number)
            return number
        return str(value)

    # -- access -------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        return DEFAULTS.get(key, default)

    def get_bool(self, key: str, default: bool = False) -> bool:
        return bool(self.get(key, default))

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(self.get(key, default))
        except (TypeError, ValueError):
            return default

    def get_time(self, key: str, default: str = "00:00") -> dtime:
        return _parse_time(self.get(key, default), _parse_time(default))

    def set(self, key: str, value: Any, notify: bool = True) -> None:
        coerced = self._coerce(key, value)
        with self._lock:
            unchanged = self._cache.get(key) == coerced and key in self._cache
            self._cache[key] = coerced
        stored = "1" if isinstance(coerced, bool) and coerced else (
            "0" if isinstance(coerced, bool) else coerced
        )
        self.repo.set_setting(key, stored)
        if notify and not unchanged:
            log.info("Setting %s = %r", key, coerced)
            self._notify(key, coerced)

    def update(self, values: Dict[str, Any]) -> None:
        for key, value in values.items():
            self.set(key, value)

    def reset_to_defaults(self) -> None:
        for key, value in DEFAULTS.items():
            self.set(key, value)

    def as_dict(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._cache)

    # -- listeners ----------------------------------------------------------
    def subscribe(self, listener: ChangeListener) -> None:
        self._listeners.append(listener)

    def _notify(self, key: str, value: Any) -> None:
        for listener in list(self._listeners):
            try:
                listener(key, value)
            except Exception:  # pragma: no cover
                log.exception("Settings listener failed for %s", key)

    # =======================================================================
    # Derived helpers used across the app
    # =======================================================================
    def in_quiet_hours(self, when: Optional[datetime] = None) -> bool:
        if not self.get_bool("quiet_hours_enabled"):
            return False
        when = when or datetime.now()
        return self._between(when.time(), self.get_time("quiet_start", "23:00"),
                             self.get_time("quiet_end", "07:00"))

    def in_work_hours(self, when: Optional[datetime] = None) -> bool:
        when = when or datetime.now()
        if when.weekday() not in self.work_days():
            return False
        return self._between(when.time(), self.get_time("work_start", "09:00"),
                             self.get_time("work_end", "19:00"))

    def in_sleep_window(self, when: Optional[datetime] = None) -> bool:
        when = when or datetime.now()
        return self._between(when.time(), self.get_time("sleep_start", "23:30"),
                             self.get_time("sleep_end", "07:00"))

    @staticmethod
    def _between(value: dtime, start: dtime, end: dtime) -> bool:
        """Inclusive-start window that correctly handles wrapping past midnight."""
        if start == end:
            return False
        if start < end:
            return start <= value < end
        return value >= start or value < end

    def work_days(self) -> List[int]:
        raw = str(self.get("work_days", "0,1,2,3,4"))
        days = []
        for part in raw.split(","):
            part = part.strip()
            if part.isdigit() and 0 <= int(part) <= 6:
                days.append(int(part))
        return days or [0, 1, 2, 3, 4]

    def reminders_allowed(self, when: Optional[datetime] = None, priority: str = "low") -> bool:
        """Whether a reminder of ``priority`` may be delivered right now."""
        if not self.get_bool("notifications_enabled"):
            return False
        when = when or datetime.now()
        if self.in_quiet_hours(when) and priority != "high":
            return False
        if self.get_bool("respect_work_hours") and not self.in_work_hours(when):
            return False
        return True

    def is_dark(self) -> bool:
        return str(self.get("theme", "dark")) != "light"

    def language(self) -> str:
        return str(self.get("language", "en"))


_SETTINGS: Optional[SettingsManager] = None


def get_settings(repo=None) -> SettingsManager:
    global _SETTINGS
    if _SETTINGS is None:
        if repo is None:
            from app.database.repository import get_repository

            repo = get_repository()
        _SETTINGS = SettingsManager(repo)
    return _SETTINGS


def reset_settings_singleton() -> None:
    global _SETTINGS
    _SETTINGS = None
