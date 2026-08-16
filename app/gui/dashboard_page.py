"""Today's health dashboard."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.database.models import ActivityKind
from app.gui.theme import category_color
from app.gui.widgets import (
    Badge,
    Card,
    ScoreRing,
    SectionTitle,
    StatTile,
    body_label,
    button,
    divider,
)
from app.health.scoring import grade, grade_color, score_breakdown
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.dashboard")

REFRESH_SECONDS = 20


class DashboardPage(QWidget):
    """Live summary of the day plus the one-tap logging buttons."""

    health_check_requested = Signal()
    reminders_page_requested = Signal()

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self._build()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(REFRESH_SECONDS * 1000)
        self.refresh()

    # -- construction -------------------------------------------------------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(18)

        # -- header ---------------------------------------------------------
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        self.greeting = QLabel(tr("Today's Health Summary"))
        self.greeting.setObjectName("H1")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("Muted")
        titles.addWidget(self.greeting)
        titles.addWidget(self.subtitle)
        header.addLayout(titles, 1)

        self.session_badge = Badge("idle", "#8fa3b8")
        header.addWidget(self.session_badge, 0, Qt.AlignTop | Qt.AlignRight)
        layout.addLayout(header)

        # -- tiles ----------------------------------------------------------
        tiles = QGridLayout()
        tiles.setSpacing(14)
        self.tile_coding = StatTile(tr("Coding Time"), "0h 00m", "today")
        self.tile_breaks = StatTile(tr("Breaks"), "0 / 10", target=10)
        self.tile_water = StatTile(tr("Water"), "0", "glasses", target=8)
        self.tile_eyes = StatTile(tr("Eye Breaks"), "0 / 20", target=20)
        self.tile_posture = StatTile(tr("Posture Checks"), "0")
        self.tile_medication = StatTile(tr("Medication"), "-")

        for column, tile in enumerate(
            (self.tile_coding, self.tile_breaks, self.tile_water,
             self.tile_eyes, self.tile_posture, self.tile_medication)
        ):
            tiles.addWidget(tile, 0, column)
            tiles.setColumnStretch(column, 1)
        layout.addLayout(tiles)

        self.tile_medication.clicked.connect(self.health_check_requested.emit)
        self.tile_water.clicked.connect(lambda: self.log_activity(ActivityKind.WATER))
        self.tile_eyes.clicked.connect(lambda: self.log_activity(ActivityKind.EYE_BREAK))
        self.tile_posture.clicked.connect(lambda: self.log_activity(ActivityKind.POSTURE_CHECK))
        self.tile_breaks.clicked.connect(lambda: self.log_activity(ActivityKind.BREAK))

        # -- score + session ------------------------------------------------
        middle = QHBoxLayout()
        middle.setSpacing(16)
        middle.addWidget(self._score_card(), 1)
        middle.addWidget(self._session_card(), 1)
        layout.addLayout(middle)

        # -- quick actions --------------------------------------------------
        layout.addWidget(self._quick_actions_card())

        # -- activity feed --------------------------------------------------
        layout.addWidget(self._activity_card())
        layout.addStretch(1)

    def _score_card(self) -> Card:
        card = Card()
        card.layout.addWidget(SectionTitle("Health score", "Weighted across today's behaviour"))

        row = QHBoxLayout()
        row.setSpacing(20)
        self.ring = ScoreRing()
        row.addWidget(self.ring, 0, Qt.AlignTop)

        self.breakdown = QVBoxLayout()
        self.breakdown.setSpacing(7)
        holder = QWidget()
        holder.setLayout(self.breakdown)
        row.addWidget(holder, 1)
        card.layout.addLayout(row)
        return card

    def _session_card(self) -> Card:
        card = Card()
        card.layout.addWidget(SectionTitle(tr("Work session"), "Detected from logon and input"))

        self.session_started = QLabel("-")
        self.session_started.setObjectName("Body")
        self.continuous = QLabel("-")
        self.continuous.setObjectName("Body")
        self.next_reminder = QLabel("-")
        self.next_reminder.setObjectName("Body")

        for caption, widget in (
            ("Session started", self.session_started),
            ("Continuous at keyboard", self.continuous),
            (tr("Next reminder"), self.next_reminder),
        ):
            row = QHBoxLayout()
            label = QLabel(caption)
            label.setObjectName("Muted")
            row.addWidget(label)
            row.addStretch(1)
            row.addWidget(widget)
            card.layout.addLayout(row)

        card.layout.addWidget(divider())
        self.held_notice = QLabel()
        self.held_notice.setObjectName("Faint")
        self.held_notice.setWordWrap(True)
        card.layout.addWidget(self.held_notice)
        card.layout.addStretch(1)
        return card

    def _quick_actions_card(self) -> Card:
        card = Card()
        card.layout.addWidget(SectionTitle("Quick log", "One tap, no dialog"))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(button(f"💧  {tr('Log water')}",
                             lambda: self.log_activity(ActivityKind.WATER)))
        row.addWidget(button(f"👁  {tr('Log eye break')}",
                             lambda: self.log_activity(ActivityKind.EYE_BREAK)))
        row.addWidget(button(f"🚶  {tr('Take a break')}",
                             lambda: self.log_activity(ActivityKind.BREAK)))
        row.addWidget(button(f"🧍  {tr('Posture check')}",
                             lambda: self.log_activity(ActivityKind.POSTURE_CHECK)))
        row.addWidget(button("🩺  Health check", self.health_check_requested.emit))
        row.addStretch(1)
        card.layout.addLayout(row)

        self.undo_row = QHBoxLayout()
        self.undo_label = QLabel()
        self.undo_label.setObjectName("Faint")
        self.undo_row.addWidget(self.undo_label)
        self.undo_button = button("Undo", self._undo_last, object_name="Ghost")
        self.undo_button.setVisible(False)
        self.undo_row.addWidget(self.undo_button)
        self.undo_row.addStretch(1)
        card.layout.addLayout(self.undo_row)
        self._last_kind: Optional[str] = None
        return card

    def _activity_card(self) -> Card:
        card = Card()
        card.layout.addWidget(
            SectionTitle("Today's reminders", "What fired and how you responded",
                         action=button("Manage", self.reminders_page_requested.emit,
                                       object_name="Ghost"))
        )
        self.feed = QVBoxLayout()
        self.feed.setSpacing(6)
        holder = QWidget()
        holder.setLayout(self.feed)
        card.layout.addWidget(holder)
        return card

    # -- actions ------------------------------------------------------------
    def log_activity(self, kind: str) -> None:
        self.ctx.repo.log_activity(kind, note="manual")
        if kind == ActivityKind.BREAK and self.ctx.tracker is not None:
            self.ctx.tracker.register_break(log_activity=False)
            if self.ctx.reminder_scheduler is not None:
                self.ctx.reminder_scheduler.on_break_taken()
        self._last_kind = kind
        self.undo_label.setText(f"Logged {kind.replace('_', ' ')}.")
        self.undo_button.setVisible(True)
        self.refresh()

    def _undo_last(self) -> None:
        if self._last_kind and self.ctx.repo.undo_last_activity(self._last_kind):
            self.undo_label.setText("Removed.")
        self.undo_button.setVisible(False)
        self._last_kind = None
        self.refresh()

    # -- refresh ------------------------------------------------------------
    def refresh(self) -> None:
        # Recomputing the day costs a handful of queries; there is no reason to
        # pay for it 3 times a minute while the window sits in the tray.
        if not self.isVisible():
            return
        try:
            self._refresh()
        except Exception:  # pragma: no cover - a UI refresh must never crash the app
            log.exception("Dashboard refresh failed")

    def _refresh(self) -> None:
        repo, settings = self.ctx.repo, self.ctx.settings
        stats = repo.recompute_day()

        self.subtitle.setText(datetime.now().strftime("%A, %d %B %Y"))

        break_target = settings.get_int("break_target", 10)
        water_target = settings.get_int("water_target", 8)
        eye_target = settings.get_int("eye_break_target", 20)

        self.tile_coding.set_value(stats.usage_label, "today")
        self.tile_breaks.set_value(f"{stats.breaks_taken} / {break_target}",
                                   progress=stats.breaks_taken)
        self.tile_water.set_value(str(stats.water_glasses), "glasses",
                                  progress=stats.water_glasses)
        self.tile_eyes.set_value(f"{stats.eye_breaks} / {eye_target}",
                                 progress=stats.eye_breaks)
        self.tile_posture.set_value(str(stats.posture_checks))

        medication_labels = {
            "yes": (tr("Completed"), "#22c55e"),
            "no": ("Not taken", "#ef4444"),
            "later": ("Postponed", "#f59e0b"),
            "unknown": (tr("Not answered"), "#8fa3b8"),
        }
        label, colour = medication_labels.get(stats.medication_status,
                                              (stats.medication_status, "#8fa3b8"))
        self.tile_medication.set_value(label)
        self.tile_medication.set_accent(colour)

        self.ring.set_score(stats.health_score, grade_color(stats.health_score),
                            grade(stats.health_score))
        self._render_breakdown(stats)
        self._render_session()
        self._render_feed()

    def _render_breakdown(self, stats) -> None:
        while self.breakdown.count():
            item = self.breakdown.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for component in score_breakdown(stats):
            row = QHBoxLayout()
            name = QLabel(component.label)
            name.setObjectName("Muted" if component.applicable else "Faint")
            row.addWidget(name)
            row.addStretch(1)
            detail = QLabel(component.detail if component.applicable else "not applicable yet")
            detail.setObjectName("Faint" if not component.applicable else "Body")
            if component.applicable:
                colour = "#22c55e" if component.value >= 0.8 else (
                    "#f59e0b" if component.value >= 0.5 else "#ef4444"
                )
                detail.setStyleSheet(f"color: {colour};")
            row.addWidget(detail)
            holder = QWidget()
            holder.setLayout(row)
            self.breakdown.addWidget(holder)

    def _render_session(self) -> None:
        tracker = self.ctx.tracker
        if tracker is None:
            self.session_badge.setText("tracking off")
            return

        state = tracker.snapshot()
        if state.active:
            self.session_badge.setText("working")
            self.session_badge.set_color("#22c55e")
        else:
            self.session_badge.setText("away")
            self.session_badge.set_color("#8fa3b8")

        self.session_started.setText(
            state.started_at.strftime("%H:%M") if state.started_at else "-"
        )
        self.continuous.setText(state.continuous_label)

        upcoming = None
        if self.ctx.reminder_scheduler is not None:
            upcoming = self.ctx.reminder_scheduler.next_reminder()
        if upcoming:
            name, when = upcoming
            self.next_reminder.setText(f"{when.strftime('%H:%M')}  ·  {name}")
        else:
            self.next_reminder.setText("none scheduled")

        held = self.ctx.notifier.deferred_count() if self.ctx.notifier else 0
        self.held_notice.setText(
            f"{held} reminder(s) are being held back while a full-screen app is active."
            if held else
            "Reminders are held back automatically during full-screen apps and calls."
        )

    def _render_feed(self) -> None:
        while self.feed.count():
            item = self.feed.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        events = self.ctx.repo.events_for_day()[:8]
        if not events:
            self.feed.addWidget(body_label("No reminders yet today."))
            return

        icons = {"done": "✓", "snooze": "⏱", "skip": "→", "ignored": "✕",
                 "pending": "…", "dismissed": "·"}
        colours = {"done": "#22c55e", "snooze": "#f59e0b", "skip": "#8fa3b8",
                   "ignored": "#ef4444", "pending": "#38bdf8", "dismissed": "#8fa3b8"}

        for event in events:
            row = QHBoxLayout()
            time_label = QLabel(event.fired_at[11:16])
            time_label.setObjectName("Faint")
            time_label.setFixedWidth(46)
            row.addWidget(time_label)

            title = QLabel(event.reminder_title)
            title.setObjectName("Body")
            row.addWidget(title, 1)

            row.addWidget(Badge(event.category, category_color(event.category)))

            status = QLabel(f"{icons.get(event.action, '·')} {event.action}")
            status.setStyleSheet(f"color: {colours.get(event.action, '#8fa3b8')};")
            status.setFixedWidth(96)
            row.addWidget(status)

            holder = QWidget()
            holder.setLayout(row)
            self.feed.addWidget(holder)
