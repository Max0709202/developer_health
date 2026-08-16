"""Local health assistant screen.

A conversation view over :class:`app.health.assistant.HealthAssistant`.  There
is no network access anywhere in this path - answers come from the bundled
knowledge base combined with the user's own recorded data.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.gui.theme import current_palette
from app.gui.widgets import Card, SectionTitle, body_label, button
from app.health.assistant import HealthAssistant
from app.health.knowledge import DISCLAIMER
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.assistant")


class MessageBubble(QFrame):
    def __init__(self, text: str, from_user: bool, urgent: bool = False) -> None:
        super().__init__()
        self.setObjectName("Card")
        colors = current_palette()
        border = colors["danger"] if urgent else (
            colors["accent"] if from_user else colors["border"]
        )
        self.setStyleSheet(
            f"QFrame#Card {{ border: 1px solid {border}; "
            f"border-radius: 14px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)

        who = QLabel("You" if from_user else "Health assistant")
        who.setObjectName("Faint")
        layout.addWidget(who)

        message = body_label(text)
        message.setStyleSheet("font-family: 'Consolas', 'Cascadia Mono', monospace;"
                              if not from_user else "")
        layout.addWidget(message)


class AssistantPage(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.assistant = ctx.assistant or HealthAssistant(ctx.repo, ctx.tracker)
        self._build()
        self._load_history()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 20)
        layout.setSpacing(14)

        layout.addWidget(
            SectionTitle(tr("Assistant"),
                         "Offline, rule-based guidance. Nothing you type leaves this computer.",
                         action=button("Clear history", self._clear, object_name="Ghost"))
        )

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        conversation = QWidget()
        self.conversation = QVBoxLayout(conversation)
        self.conversation.setSpacing(12)
        self.conversation.addStretch(1)
        self.scroll.setWidget(conversation)
        layout.addWidget(self.scroll, 1)

        suggestions = QHBoxLayout()
        suggestions.setSpacing(8)
        for question in HealthAssistant.suggested_questions()[:4]:
            chip = button(question, lambda _=False, q=question: self._ask(q), object_name="Ghost")
            suggestions.addWidget(chip)
        suggestions.addStretch(1)
        layout.addLayout(suggestions)

        entry = QHBoxLayout()
        entry.setSpacing(8)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Describe what you feel, e.g. 'my neck hurts after long calls'")
        self.input.returnPressed.connect(self._on_submit)
        entry.addWidget(self.input, 1)
        entry.addWidget(button("Ask", self._on_submit, primary=True))
        layout.addLayout(entry)

        disclaimer = QLabel(DISCLAIMER)
        disclaimer.setObjectName("Faint")
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)

    # -- conversation -------------------------------------------------------
    def _load_history(self) -> None:
        history = self.ctx.repo.assistant_history(limit=8)
        if not history:
            self._add_bubble(
                "Hello. Tell me what is bothering you - eyes, neck, wrists, "
                "sitting, digestion, sleep or stress - and I will suggest what "
                "usually helps.\n\nYou can also ask \"how am I doing today?\".",
                from_user=False,
            )
            return
        for entry in history:
            self._add_bubble(entry["question"], from_user=True)
            self._add_bubble(entry["answer"], from_user=False)

    def _on_submit(self) -> None:
        question = self.input.text().strip()
        if question:
            self.input.clear()
            self._ask(question)

    def _ask(self, question: str) -> None:
        self._add_bubble(question, from_user=True)
        try:
            answer = self.assistant.ask(question)
        except Exception:
            log.exception("Assistant failed")
            self._add_bubble("Something went wrong building that answer.", from_user=False)
            return
        self._add_bubble(answer.text, from_user=False, urgent=answer.urgent)

    def _add_bubble(self, text: str, from_user: bool, urgent: bool = False) -> None:
        bubble = MessageBubble(text, from_user, urgent)
        self.conversation.insertWidget(self.conversation.count() - 1, bubble)
        self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum())

    def _clear(self) -> None:
        self.ctx.repo.clear_assistant_history()
        while self.conversation.count() > 1:
            item = self.conversation.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._load_history()
