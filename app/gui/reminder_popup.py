"""In-app reminder card.

A frameless toast-style window in the bottom-right corner.  It deliberately
never takes keyboard focus (``WA_ShowWithoutActivating``) so it cannot steal a
keystroke from the editor, and it fades in rather than appearing abruptly.

Three responses are always available - Done, Snooze and Skip today - because a
reminder you cannot dismiss is a reminder you learn to hate.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.gui.theme import category_color, priority_color
from app.gui.widgets import Badge, add_shadow, button
from app.notifications.manager import ACTION_DONE, ACTION_SKIP, ACTION_SNOOZE
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.popup")

POPUP_WIDTH = 380
MARGIN = 18
GAP = 12


class ReminderPopup(QWidget):
    """One reminder card."""

    responded = Signal(int, str)   # event_id, action
    closed = Signal(object)        # self

    def __init__(self, payload, snooze_minutes: int = 10,
                 auto_hide_seconds: int = 0) -> None:
        super().__init__(None)
        self.payload = payload
        self.snooze_minutes = snooze_minutes
        self._answered = False

        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(POPUP_WIDTH + 2 * 12)

        self._build()

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(220)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

        self._auto_hide: Optional[QTimer] = None
        if auto_hide_seconds > 0:
            self._auto_hide = QTimer(self)
            self._auto_hide.setSingleShot(True)
            self._auto_hide.timeout.connect(self._on_timeout)
            self._auto_hide.start(auto_hide_seconds * 1000)

    # -- construction -------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setObjectName("ToastCard")
        accent = priority_color(self.payload.priority)
        card.setStyleSheet(f"QFrame#ToastCard {{ border-left: 4px solid {accent}; }}")
        add_shadow(card, blur=38, alpha=140, y_offset=8)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)

        title = QLabel(self.payload.title)
        title.setObjectName("H3")
        title.setWordWrap(True)
        header.addWidget(title, 1)

        reminder = self.payload.reminder
        if reminder.category:
            header.addWidget(Badge(reminder.category, category_color(reminder.category)))
        if self.payload.is_escalation:
            header.addWidget(Badge(f"reminder {self.payload.level + 1}", accent))

        close = button("✕", self._on_dismiss, object_name="Ghost")
        close.setFixedSize(26, 26)
        close.setToolTip("Dismiss")
        header.addWidget(close)
        layout.addLayout(header)

        message = QLabel(self.payload.message)
        message.setObjectName("Body")
        message.setWordWrap(True)
        message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(message)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(button(tr("Done"), self._on_done, primary=True))
        actions.addWidget(
            button(f"{tr('Snooze')} {self.snooze_minutes}m", self._on_snooze)
        )
        actions.addWidget(button(tr("Skip today"), self._on_skip, object_name="Ghost"))
        actions.addStretch(1)
        layout.addLayout(actions)

    # -- placement and animation -------------------------------------------
    def show_at(self, bottom_offset: int) -> None:
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 720)
        self.adjustSize()
        x = area.right() - self.width() - MARGIN
        y = area.bottom() - self.height() - MARGIN - bottom_offset
        self.move(x, max(area.top() + MARGIN, y))

        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

    def dismiss(self) -> None:
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        try:
            self._fade.finished.disconnect()
        except (RuntimeError, TypeError):
            pass
        self._fade.finished.connect(self._finish_close)
        self._fade.start()

    def _finish_close(self) -> None:
        self.hide()
        self.closed.emit(self)
        self.deleteLater()

    # -- responses ----------------------------------------------------------
    def _respond(self, action: str) -> None:
        if self._answered:
            return
        self._answered = True
        if self._auto_hide is not None:
            self._auto_hide.stop()
        self.responded.emit(self.payload.event_id, action)
        self.dismiss()

    def _on_done(self) -> None:
        self._respond(ACTION_DONE)

    def _on_snooze(self) -> None:
        self._respond(ACTION_SNOOZE)

    def _on_skip(self) -> None:
        self._respond(ACTION_SKIP)

    def _on_dismiss(self) -> None:
        # An explicit ✕ is a dismissal, not a completion - recorded as such.
        self._respond("dismissed")

    def _on_timeout(self) -> None:
        """Left unanswered: fade away and let the manager record it."""
        if not self._answered:
            log.debug("Popup for %r timed out", self.payload.title)
            self.dismiss()


class PopupStack:
    """Keeps concurrent reminder cards from overlapping."""

    def __init__(self, on_response, settings) -> None:
        self.on_response = on_response
        self.settings = settings
        self._popups: List[ReminderPopup] = []

    def present(self, payload) -> ReminderPopup:
        popup = ReminderPopup(
            payload,
            snooze_minutes=self.settings.get_int("snooze_minutes", 10),
            auto_hide_seconds=0 if payload.priority == "high" else 90,
        )
        popup.responded.connect(self.on_response)
        popup.closed.connect(self._remove)

        offset = sum(existing.height() + GAP for existing in self._popups)
        self._popups.append(popup)
        popup.show_at(offset)
        return popup

    def _remove(self, popup: ReminderPopup) -> None:
        if popup in self._popups:
            self._popups.remove(popup)
        self._reflow()

    def _reflow(self) -> None:
        offset = 0
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 720)
        for popup in self._popups:
            y = area.bottom() - popup.height() - MARGIN - offset
            popup.move(area.right() - popup.width() - MARGIN, max(area.top() + MARGIN, y))
            offset += popup.height() + GAP

    def close_all(self) -> None:
        for popup in list(self._popups):
            popup.dismiss()
        self._popups.clear()

    def count(self) -> int:
        return len(self._popups)
