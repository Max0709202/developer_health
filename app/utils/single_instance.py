"""Guard that keeps only one guardian running per user session.

On Windows a named mutex is the idiomatic mechanism and is released by the
kernel even if the process is killed.  Elsewhere (and when pywin32 is absent)
we fall back to an exclusively-locked file.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

from app.utils.logging_setup import get_logger
from app.utils.paths import data_dir

log = get_logger("single_instance")


class SingleInstance:
    """Process lock.  ``acquired`` reports whether this process is the first."""

    def __init__(self, name: str = "DeveloperHealthGuardian") -> None:
        self.name = name
        self.acquired = False
        self._mutex = None
        self._fh = None

    def acquire(self) -> bool:
        if sys.platform == "win32":
            self.acquired = self._acquire_mutex()
        else:
            self.acquired = self._acquire_lockfile()
        return self.acquired

    def _acquire_mutex(self) -> bool:
        try:
            import win32api
            import win32event
            import winerror
        except ImportError:
            return self._acquire_lockfile()

        self._mutex = win32event.CreateMutex(None, False, f"Local\\{self.name}")
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            log.warning("Another instance already holds the mutex")
            return False
        return True

    def _acquire_lockfile(self) -> bool:
        path = data_dir() / f"{self.name}.lock"
        try:
            self._fh = open(path, "w", encoding="utf-8")
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fh.write(str(os.getpid()))
            self._fh.flush()
            return True
        except OSError:
            log.warning("Lock file %s is held by another instance", path)
            if self._fh is not None:
                self._fh.close()
                self._fh = None
            return False

    def release(self) -> None:
        if self._mutex is not None:
            try:
                import win32api

                win32api.CloseHandle(self._mutex)
            except Exception:  # pragma: no cover - best effort on shutdown
                pass
            self._mutex = None
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
        self.acquired = False

    def __enter__(self) -> "SingleInstance":
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


_INSTANCE: Optional[SingleInstance] = None


def hold_single_instance(name: str = "DeveloperHealthGuardian") -> bool:
    """Acquire the process-wide lock, keeping a module reference alive."""
    global _INSTANCE
    _INSTANCE = SingleInstance(name)
    return _INSTANCE.acquire()
