"""Rotating-file logging.

Kept deliberately small: the guardian runs all day, so logs are capped at a
few hundred kilobytes to stay friendly to the user's disk.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys

from app.utils.paths import log_dir

_CONFIGURED = False
_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-28s | %(message)s"


def setup_logging(level: int = logging.INFO, console: bool = True) -> logging.Logger:
    """Configure root logging once and return the application logger."""
    global _CONFIGURED
    root = logging.getLogger()
    if _CONFIGURED:
        return logging.getLogger("dhg")

    root.setLevel(level)
    formatter = logging.Formatter(_FORMAT)

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir() / "guardian.log",
        maxBytes=512 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # A windowed (pythonw / --noconsole) build has no usable stdout.
    if console and sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(formatter)
        root.addHandler(stream)

    # APScheduler is chatty about every job it queues.
    logging.getLogger("apscheduler").setLevel(logging.WARNING)

    _CONFIGURED = True
    return logging.getLogger("dhg")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"dhg.{name}")
