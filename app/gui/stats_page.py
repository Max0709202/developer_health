"""Health statistics and the weekly report."""

from __future__ import annotations

import csv
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.gui.widgets import BarChart, Card, SectionTitle, body_label, button, divider
from app.health.scoring import grade, grade_color, weekly_recommendations
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.stats")

RANGES = [(7, "Last 7 days"), (14, "Last 14 days"), (30, "Last 30 days")]
WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class StatsPage(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self._days = 7
        self._build()
        self.refresh()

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

        self.range_input = QComboBox()
        for days, label in RANGES:
            self.range_input.addItem(label, days)
        self.range_input.currentIndexChanged.connect(self._on_range_changed)

        controls = QWidget()
        controls_row = QHBoxLayout(controls)
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(8)
        controls_row.addWidget(self.range_input)
        controls_row.addWidget(button("Export CSV", self._export_csv))

        layout.addWidget(
            SectionTitle(tr("Statistics"), "Everything below is computed locally",
                         action=controls)
        )

        # -- summary tiles ---------------------------------------------------
        self.summary_card = Card()
        layout.addWidget(self.summary_card)

        # -- score chart -----------------------------------------------------
        chart_card = Card()
        chart_card.layout.addWidget(SectionTitle("Daily health score", "0-100 per day"))
        self.chart = BarChart()
        chart_card.layout.addWidget(self.chart)
        layout.addWidget(chart_card)

        # -- report ----------------------------------------------------------
        self.report_card = Card()
        layout.addWidget(self.report_card)

        # -- table -----------------------------------------------------------
        table_card = Card()
        table_card.layout.addWidget(SectionTitle("Daily detail", ""))
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Date", "Screen time", "Breaks", "Completed", "Ignored",
             "Water", "Medication", "Score"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(280)
        table_card.layout.addWidget(self.table)
        layout.addWidget(table_card)
        layout.addStretch(1)

    def _on_range_changed(self) -> None:
        self._days = int(self.range_input.currentData())
        self.refresh()

    # -- data ---------------------------------------------------------------
    def refresh(self) -> None:
        if not self.isVisible():
            return
        try:
            self._refresh()
        except Exception:  # pragma: no cover
            log.exception("Statistics refresh failed")

    def _refresh(self) -> None:
        repo = self.ctx.repo
        stats_list = repo.recompute_range(self._days)
        active = [s for s in stats_list if s.usage_seconds > 0]

        self._render_summary(stats_list, active)
        self._render_chart(stats_list)
        self._render_report(stats_list, active)
        self._render_table(stats_list)

    def _render_summary(self, stats_list, active) -> None:
        card = self.summary_card
        while card.layout.count():
            item = card.layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        card.layout.addWidget(
            SectionTitle(f"{self._days}-day overview",
                         f"{len(active)} active day(s) recorded")
        )

        if not active:
            card.layout.addWidget(body_label("No activity recorded in this period yet."))
            return

        avg_hours = sum(s.usage_seconds for s in active) / len(active) / 3600.0
        fired = sum(s.reminders_fired for s in active)
        completed = sum(s.reminders_completed for s in active)
        ignored = sum(s.reminders_ignored for s in active)
        compliance = (completed / fired * 100.0) if fired else 0.0
        avg_score = sum(s.health_score for s in active) / len(active)
        total_breaks = sum(s.breaks_taken for s in active)

        grid = QHBoxLayout()
        grid.setSpacing(26)
        for label, value, colour in (
            (tr("Average coding"), f"{avg_hours:.1f} h/day", None),
            (tr("Break compliance"), f"{compliance:.0f}%",
             "#22c55e" if compliance >= 70 else "#f59e0b" if compliance >= 45 else "#ef4444"),
            ("Breaks taken", str(total_breaks), None),
            ("Reminders ignored", str(ignored), "#ef4444" if ignored > completed else None),
            ("Average score", f"{avg_score:.0f}", grade_color(int(avg_score))),
        ):
            column = QVBoxLayout()
            column.setSpacing(2)
            caption = QLabel(label.upper())
            caption.setObjectName("TileLabel")
            number = QLabel(value)
            number.setObjectName("TileValue")
            if colour:
                number.setStyleSheet(f"color: {colour};")
            column.addWidget(caption)
            column.addWidget(number)
            holder = QWidget()
            holder.setLayout(column)
            grid.addWidget(holder)
        grid.addStretch(1)
        card.layout.addLayout(grid)

    def _render_chart(self, stats_list) -> None:
        bars = []
        for stats in stats_list:
            day = date.fromisoformat(stats.day)
            label = WEEKDAY_LABELS[day.weekday()] if self._days <= 14 else day.strftime("%d")
            bars.append((label, stats.health_score, grade_color(stats.health_score)))
        self.chart.set_data(bars)

    def _render_report(self, stats_list, active) -> None:
        card = self.report_card
        while card.layout.count():
            item = card.layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        end = date.today()
        start = end - timedelta(days=self._days - 1)
        most_ignored = self.ctx.repo.most_ignored_reminder(start.isoformat(), end.isoformat())

        card.layout.addWidget(
            SectionTitle(tr("Weekly Health Report"),
                         f"{start.strftime('%d %b')} - {end.strftime('%d %b %Y')}")
        )

        if not active:
            card.layout.addWidget(body_label("Not enough data for a report yet."))
            return

        avg_hours = sum(s.usage_seconds for s in active) / len(active) / 3600.0
        fired = sum(s.reminders_fired for s in active)
        completed = sum(s.reminders_completed for s in active)
        compliance = (completed / fired * 100.0) if fired else 0.0
        avg_score = int(sum(s.health_score for s in active) / len(active))

        lines = [
            f"{tr('Average coding')}: {avg_hours:.1f} hours/day",
            f"{tr('Break compliance')}: {compliance:.0f}%",
            f"Average health score: {avg_score}/100 ({grade(avg_score)})",
        ]
        if most_ignored:
            lines.append(f"{tr('Most ignored reminder')}: {most_ignored[0]} "
                         f"({most_ignored[1]} times)")
        card.layout.addWidget(body_label("\n".join(lines)))
        card.layout.addWidget(divider())

        recommendation_title = QLabel(tr("Recommendation"))
        recommendation_title.setObjectName("H3")
        card.layout.addWidget(recommendation_title)
        for tip in weekly_recommendations(stats_list, most_ignored):
            card.layout.addWidget(body_label(f"•  {tip}"))

    def _render_table(self, stats_list) -> None:
        self.table.setRowCount(len(stats_list))
        for row, stats in enumerate(reversed(stats_list)):
            day = date.fromisoformat(stats.day)
            values = [
                f"{WEEKDAY_LABELS[day.weekday()]} {day.strftime('%d %b')}",
                stats.usage_label,
                str(stats.breaks_taken),
                str(stats.reminders_completed),
                str(stats.reminders_ignored),
                str(stats.water_glasses),
                stats.medication_status,
                str(stats.health_score),
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter if column else Qt.AlignVCenter)
                if column == 7:
                    item.setForeground(QColor(grade_color(stats.health_score)))
                self.table.setItem(row, column, item)

    # -- export -------------------------------------------------------------
    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export statistics",
            f"health-stats-{date.today().isoformat()}.csv",
            "CSV files (*.csv)",
        )
        if not path:
            return
        try:
            stats_list = self.ctx.repo.recompute_range(self._days)
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow([
                    "day", "usage_seconds", "breaks", "reminders_fired",
                    "completed", "ignored", "snoozed", "water", "eye_breaks",
                    "posture_checks", "medication", "health_score",
                ])
                for stats in stats_list:
                    writer.writerow([
                        stats.day, stats.usage_seconds, stats.breaks_taken,
                        stats.reminders_fired, stats.reminders_completed,
                        stats.reminders_ignored, stats.reminders_snoozed,
                        stats.water_glasses, stats.eye_breaks, stats.posture_checks,
                        stats.medication_status, stats.health_score,
                    ])
            QMessageBox.information(self, "Export complete", f"Saved to:\n{path}")
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))
