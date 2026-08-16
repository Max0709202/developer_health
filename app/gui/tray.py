"""System tray icon.

The guardian lives in the tray: closing the dashboard window never stops the
protection, and every important action is reachable from the tray menu.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.tray")

PAUSE_OPTIONS = [(30, "30 minutes"), (60, "1 hour"), (180, "3 hours")]


class TrayIcon(QObject):
    """Wraps ``QSystemTrayIcon`` and exposes intent as Qt signals."""

    open_dashboard = Signal()
    health_check = Signal()
    take_break = Signal()
    pause_requested = Signal(int)   # minutes; 0 means resume
    quit_requested = Signal()

    def __init__(self, icon: QIcon, parent=None) -> None:
        super().__init__(parent)
        self.tray = QSystemTrayIcon(icon, parent)
        self.tray.setToolTip("Developer Health Guardian")
        self._paused = False
        self._build_menu()
        self.tray.activated.connect(self._on_activated)

    def _build_menu(self) -> None:
        menu = QMenu()

        self.action_open = QAction(tr("Open dashboard"), self)
        self.action_open.triggered.connect(self.open_dashboard.emit)
        menu.addAction(self.action_open)

        self.action_check = QAction("Run health check", self)
        self.action_check.triggered.connect(self.health_check.emit)
        menu.addAction(self.action_check)

        self.action_break = QAction("I am taking a break", self)
        self.action_break.triggered.connect(self.take_break.emit)
        menu.addAction(self.action_break)

        menu.addSeparator()

        self.pause_menu = QMenu(tr("Pause reminders"), menu)
        for minutes, label in PAUSE_OPTIONS:
            action = QAction(label, self)
            action.triggered.connect(lambda _checked=False, m=minutes: self.pause_requested.emit(m))
            self.pause_menu.addAction(action)
        menu.addMenu(self.pause_menu)

        self.action_resume = QAction(tr("Resume reminders"), self)
        self.action_resume.triggered.connect(lambda: self.pause_requested.emit(0))
        self.action_resume.setVisible(False)
        menu.addAction(self.action_resume)

        menu.addSeparator()

        self.action_quit = QAction(tr("Quit"), self)
        self.action_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(self.action_quit)

        self.menu = menu
        self.tray.setContextMenu(menu)

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_dashboard.emit()

    # -- state --------------------------------------------------------------
    def set_paused(self, paused: bool, until: Optional[str] = None) -> None:
        self._paused = paused
        self.pause_menu.menuAction().setVisible(not paused)
        self.action_resume.setVisible(paused)
        if paused and until:
            self.action_resume.setText(f"{tr('Resume reminders')} (paused until {until})")
        else:
            self.action_resume.setText(tr("Resume reminders"))

    def set_summary(self, text: str) -> None:
        self.tray.setToolTip(f"Developer Health Guardian\n{text}")

    def show(self) -> None:
        self.tray.show()

    def hide(self) -> None:
        self.tray.hide()

    def message(self, title: str, body: str, seconds: int = 6) -> None:
        """Balloon fallback when no toast backend is available."""
        try:
            self.tray.showMessage(title, body, QSystemTrayIcon.Information, seconds * 1000)
        except Exception:  # pragma: no cover
            log.debug("Tray balloon failed", exc_info=True)
