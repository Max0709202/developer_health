"""Developer health knowledge base browser."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.gui.widgets import Card, SectionTitle, body_label, divider
from app.health.knowledge import DISCLAIMER, TOPICS, search_topics
from app.utils.i18n import tr


class TopicCard(Card):
    def __init__(self, topic) -> None:
        super().__init__()
        header = QHBoxLayout()
        icon = QLabel(topic.icon)
        icon.setStyleSheet("font-size: 26px;")
        header.addWidget(icon, 0, Qt.AlignTop)
        header.addWidget(SectionTitle(topic.title, topic.summary), 1)
        self.layout.addLayout(header)
        self.layout.addWidget(divider())

        columns = QHBoxLayout()
        columns.setSpacing(24)

        warnings = QVBoxLayout()
        warnings.setSpacing(4)
        warning_title = QLabel("Watch out for")
        warning_title.setObjectName("H3")
        warning_title.setStyleSheet("color: #f59e0b;")
        warnings.addWidget(warning_title)
        for item in topic.warnings:
            warnings.addWidget(body_label(f"•  {item}"))
        warnings.addStretch(1)

        advice = QVBoxLayout()
        advice.setSpacing(4)
        advice_title = QLabel("What to do")
        advice_title.setObjectName("H3")
        advice_title.setStyleSheet("color: #22c55e;")
        advice.addWidget(advice_title)
        for item in topic.recommendations:
            advice.addWidget(body_label(f"•  {item}"))
        advice.addStretch(1)

        for column in (warnings, advice):
            holder = QWidget()
            holder.setLayout(column)
            columns.addWidget(holder, 1)
        self.layout.addLayout(columns)

        if topic.quick_actions:
            self.layout.addWidget(divider())
            quick = QLabel("Right now: " + "   ·   ".join(topic.quick_actions))
            quick.setObjectName("Muted")
            quick.setWordWrap(True)
            self.layout.addWidget(quick)


class KnowledgePage(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self._build()
        self.render_topics(TOPICS)

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        self.layout_content = QVBoxLayout(content)
        self.layout_content.setContentsMargins(28, 26, 28, 26)
        self.layout_content.setSpacing(18)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: neck, wrist, eyes, sleep, sitting...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        self.search.setMaximumWidth(360)

        self.layout_content.addWidget(
            SectionTitle(tr("Knowledge"),
                         "Offline reference for the occupational risks of long "
                         "programming days", action=self.search)
        )

        disclaimer = QLabel(DISCLAIMER)
        disclaimer.setObjectName("Faint")
        disclaimer.setWordWrap(True)
        self.layout_content.addWidget(disclaimer)

        self.topics_holder = QVBoxLayout()
        self.topics_holder.setSpacing(16)
        holder = QWidget()
        holder.setLayout(self.topics_holder)
        self.layout_content.addWidget(holder)
        self.layout_content.addStretch(1)

    def _on_search(self, text: str) -> None:
        query = text.strip()
        if not query:
            self.render_topics(TOPICS)
            return
        matches = search_topics(query)
        if not matches:
            matches = [t for t in TOPICS if query.lower() in t.title.lower()]
        self.render_topics(matches)

    def render_topics(self, topics) -> None:
        while self.topics_holder.count():
            item = self.topics_holder.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not topics:
            self.topics_holder.addWidget(body_label("No topic matches that search."))
            return
        for topic in topics:
            self.topics_holder.addWidget(TopicCard(topic))

    def show_topic(self, key: str) -> None:
        """Jump straight to one topic (used by 'learn more' links)."""
        from app.health.knowledge import get_topic

        topic = get_topic(key)
        self.search.setText("")
        self.render_topics([topic] if topic else TOPICS)
