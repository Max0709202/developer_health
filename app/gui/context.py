"""Shared application context passed to every page.

One object instead of five constructor arguments per widget - and one obvious
place to look when wiring new UI to the domain layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class AppContext:
    repo: object
    settings: object
    tracker: object = None
    notifier: object = None
    scheduler: object = None
    reminder_scheduler: object = None
    assistant: object = None

    def refresh_stats(self):
        return self.repo.recompute_day()
