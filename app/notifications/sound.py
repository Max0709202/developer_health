"""Notification sounds.

Uses ``winsound`` on Windows (no extra dependency, no audio device held open)
and degrades to silence everywhere else.
"""

from __future__ import annotations

import sys
import threading

from app.utils.logging_setup import get_logger
from app.utils.paths import resources_dir

log = get_logger("sound")

IS_WINDOWS = sys.platform == "win32"

# Priority -> Windows system sound alias.
_ALIASES = {
    "low": "SystemAsterisk",
    "medium": "SystemExclamation",
    "high": "SystemHand",
}


def play(priority: str = "low", enabled: bool = True) -> None:
    """Play a short chime without blocking the caller."""
    if not enabled or not IS_WINDOWS:
        return
    threading.Thread(target=_play_blocking, args=(priority,), daemon=True).start()


def _play_blocking(priority: str) -> None:
    try:
        import winsound

        custom = resources_dir() / "sounds" / f"{priority}.wav"
        if custom.exists():
            winsound.PlaySound(str(custom), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        winsound.PlaySound(
            _ALIASES.get(priority, "SystemAsterisk"), winsound.SND_ALIAS | winsound.SND_ASYNC
        )
    except Exception:  # pragma: no cover - audio must never break a reminder
        log.debug("Could not play notification sound", exc_info=True)
