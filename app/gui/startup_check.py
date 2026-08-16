"""The startup health check.

Shown when the user arrives at the machine: boot, Windows logon, wake from
sleep or screen unlock.  It is the one modal in the product, so it is kept
short - two questions, answerable in about five seconds - and it can always be
dismissed.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from app.database.models import HealthCheck
from app.gui.widgets import RatingSelector, add_shadow, button, divider
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.startup_check")

MEDICATION_YES = "yes"
MEDICATION_NO = "no"
MEDICATION_LATER = "later"


class StartupHealthCheckDialog(QDialog):
    """Modal health check.  Emits :attr:`submitted` with the stored answers."""

    submitted = Signal(object)
    remind_later = Signal()

    def __init__(self, repo, trigger: str = "startup", parent=None,
                 medication_tracking: bool = True) -> None:
        super().__init__(parent)
        self.repo = repo
        self.trigger = trigger
        self.medication_tracking = medication_tracking
        self._medication: Optional[str] = None

        self.setWindowTitle(tr("Developer Health Check"))
        self.setWindowFlags(
            Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self._build()
        self._centre()

    # -- construction -------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)

        card = QFrame()
        card.setObjectName("ModalCard")
        card.setMinimumWidth(520)
        add_shadow(card, blur=46, alpha=150, y_offset=10)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(30, 26, 30, 24)
        layout.setSpacing(16)

        title = QLabel(tr("Developer Health Check"))
        title.setObjectName("H1")
        layout.addWidget(title)

        welcome = QLabel(f"{tr('Welcome back.')}\n\n{tr('Before starting development:')}")
        welcome.setObjectName("Muted")
        welcome.setWordWrap(True)
        layout.addWidget(welcome)

        layout.addWidget(divider())

        if self.medication_tracking:
            layout.addLayout(self._medication_block())
            layout.addWidget(divider())

        condition = QLabel(f"2. {tr('How is your current condition?')}"
                           if self.medication_tracking
                           else tr("How is your current condition?"))
        condition.setObjectName("H3")
        layout.addWidget(condition)

        self.energy = RatingSelector(tr("Energy"), "Exhausted", "Full of energy")
        self.stress = RatingSelector(tr("Stress"), "Calm", "Overwhelmed")
        self.discomfort = RatingSelector(tr("Body discomfort"), "None", "Significant")
        for selector in (self.energy, self.stress, self.discomfort):
            layout.addWidget(selector)

        self.note = QLineEdit()
        self.note.setPlaceholderText("Anything worth noting today? (optional)")
        layout.addWidget(self.note)

        layout.addWidget(divider())
        layout.addLayout(self._footer())

    def _medication_block(self) -> QVBoxLayout:
        block = QVBoxLayout()
        block.setSpacing(10)

        question = QLabel(
            f"1. {tr('Are you taking your essential health medications normally?')}"
        )
        question.setObjectName("H3")
        question.setWordWrap(True)
        block.addWidget(question)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.medication_buttons = {}
        for value, label in (
            (MEDICATION_YES, tr("Yes")),
            (MEDICATION_NO, tr("No")),
            (MEDICATION_LATER, tr("Remind me later")),
        ):
            widget = QPushButton(label)
            widget.setCheckable(True)
            widget.setCursor(Qt.PointingHandCursor)
            widget.clicked.connect(lambda _checked=False, v=value: self._choose_medication(v))
            self.medication_buttons[value] = widget
            row.addWidget(widget)
        row.addStretch(1)
        block.addLayout(row)
        return block

    def _footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        hint = QLabel("Answers are stored only on this computer.")
        hint.setObjectName("Faint")
        row.addWidget(hint)
        row.addStretch(1)

        self.skip_button = button("Not now", self._on_skip, object_name="Ghost")
        row.addWidget(self.skip_button)

        self.save_button = button("Start working", self._on_save, primary=True)
        self.save_button.setDefault(True)
        row.addWidget(self.save_button)
        return row

    def _centre(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        self.adjustSize()
        self.move(
            geometry.center().x() - self.width() // 2,
            geometry.center().y() - self.height() // 2,
        )

    # -- interaction --------------------------------------------------------
    def _choose_medication(self, value: str) -> None:
        self._medication = value
        for key, widget in self.medication_buttons.items():
            widget.setChecked(key == value)

    def _on_save(self) -> None:
        check = HealthCheck(
            trigger=self.trigger,
            medication=self._medication if self.medication_tracking else None,
            energy=self.energy.value(),
            stress=self.stress.value(),
            discomfort=self.discomfort.value(),
            note=self.note.text().strip(),
        )
        try:
            self.repo.save_health_check(check)
            self.repo.recompute_day()
        except Exception:
            log.exception("Could not store the health check")
        self.submitted.emit(check)
        if self._medication == MEDICATION_LATER:
            self.remind_later.emit()
        self.accept()

    def _on_skip(self) -> None:
        log.info("Health check dismissed without answers")
        self.reject()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.key() == Qt.Key_Escape:
            self._on_skip()
            return
        super().keyPressEvent(event)
