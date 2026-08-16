"""Filesystem locations used by the application.

The application is designed to run both from source and from a PyInstaller
one-file bundle.  When frozen, writable data must not live next to the
executable (it may be in ``Program Files``), so we fall back to ``%APPDATA%``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "DeveloperHealthGuardian"


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    """Directory containing ``main.py`` (source layout) or the bundle root."""
    if is_frozen():
        # PyInstaller unpacks read-only resources into ``sys._MEIPASS``.
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """Writable directory for the database, logs and generated files.

    Honours ``DHG_DATA_DIR`` so tests and portable installs can redirect it.
    """
    override = os.environ.get("DHG_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif is_frozen():
        base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
        path = Path(base) / APP_DIR_NAME
    else:
        path = project_root() / "database"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / "health.db"


def log_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resources_dir() -> Path:
    return project_root() / "resources"


def icons_dir() -> Path:
    path = resources_dir() / "icons"
    path.mkdir(parents=True, exist_ok=True)
    return path


def icon_path(name: str = "app.ico") -> Path:
    return icons_dir() / name


def executable_path() -> str:
    """Command used to relaunch the app - used for the Windows startup entry."""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}"'
    main_py = project_root() / "main.py"
    return f'"{Path(sys.executable).resolve()}" "{main_py}"'
