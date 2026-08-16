"""Settings screen.

The form is generated from :mod:`app.settings.defaults`, so adding a
preference is a one-line data change rather than new widget code.  A few keys
have side effects (startup registry, theme, language) and are handled
explicitly in :meth:`SettingsPage._on_changed`.
"""

from __future__ import annotations

from typing import Dict

from PySide6.QtCore import QTime, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.gui.widgets import Card, SectionTitle, body_label, button, divider
from app.settings.defaults import BOOL, CHOICE, INT, SECTIONS, SETTINGS, STR, TIME
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger
from app.utils.paths import data_dir, database_path
from app.utils.win_integration import IS_WINDOWS, is_run_at_startup, set_run_at_startup

log = get_logger("gui.settings")


class SettingsPage(QWidget):
    theme_changed = Signal(bool)
    language_changed = Signal(str)
    schedule_changed = Signal()

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self._widgets: Dict[str, QWidget] = {}
        self._loading = False
        self._build()
        self.reload()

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

        layout.addWidget(
            SectionTitle(tr("Settings"),
                         "Preferences are stored in your local database and take effect "
                         "immediately unless noted.")
        )

        for section in SECTIONS:
            layout.addWidget(self._section_card(section))

        layout.addWidget(self._maintenance_card())
        layout.addStretch(1)

    def _section_card(self, section: str) -> Card:
        card = Card()
        card.layout.addWidget(SectionTitle(section, ""))

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        for spec in SETTINGS:
            if spec.section != section:
                continue
            widget = self._widget_for(spec)
            self._widgets[spec.key] = widget

            if spec.type == BOOL:
                widget.setText(spec.label)
                form.addRow("", widget)
            else:
                form.addRow(spec.label, widget)

            if spec.help:
                help_label = QLabel(spec.help)
                help_label.setObjectName("Faint")
                help_label.setWordWrap(True)
                form.addRow("", help_label)

        card.layout.addLayout(form)
        return card

    def _widget_for(self, spec) -> QWidget:
        if spec.type == BOOL:
            widget = QCheckBox()
            widget.toggled.connect(lambda value, key=spec.key: self._on_changed(key, value))
            return widget

        if spec.type == INT:
            widget = QSpinBox()
            widget.setRange(spec.minimum or 0, spec.maximum or 9999)
            if spec.suffix:
                widget.setSuffix(spec.suffix)
            widget.valueChanged.connect(lambda value, key=spec.key: self._on_changed(key, value))
            return widget

        if spec.type == TIME:
            widget = QTimeEdit()
            widget.setDisplayFormat("HH:mm")
            widget.timeChanged.connect(
                lambda value, key=spec.key: self._on_changed(key, value.toString("HH:mm"))
            )
            return widget

        if spec.type == CHOICE:
            widget = QComboBox()
            for value, label in spec.choices:
                widget.addItem(label, value)
            widget.currentIndexChanged.connect(
                lambda _index, key=spec.key, combo=widget: self._on_changed(key, combo.currentData())
            )
            return widget

        widget = QLineEdit()
        widget.editingFinished.connect(
            lambda key=spec.key, line=widget: self._on_changed(key, line.text())
        )
        return widget

    def _maintenance_card(self) -> Card:
        card = Card()
        card.layout.addWidget(SectionTitle("Data", "Everything stays on this machine"))

        encrypted = getattr(self.ctx.repo.db, "encrypted", False)
        card.layout.addWidget(body_label(
            f"Database: {database_path()}\n"
            f"Encryption: {'SQLCipher (active)' if encrypted else 'not active - see README'}\n"
            f"Data folder: {data_dir()}"
        ))
        card.layout.addWidget(divider())

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(button("Restore built-in reminders", self._restore_library))
        row.addWidget(button("Recompute statistics", self._recompute))
        row.addWidget(button("Delete all history", self._delete_history, object_name="Danger"))
        row.addStretch(1)
        card.layout.addLayout(row)
        return card

    # -- loading and saving -------------------------------------------------
    def reload(self) -> None:
        self._loading = True
        try:
            for spec in SETTINGS:
                widget = self._widgets.get(spec.key)
                if widget is None:
                    continue
                value = self.ctx.settings.get(spec.key, spec.default)
                if spec.type == BOOL:
                    widget.setChecked(bool(value))
                elif spec.type == INT:
                    widget.setValue(int(value))
                elif spec.type == TIME:
                    hour, minute = str(value).split(":")[:2]
                    widget.setTime(QTime(int(hour), int(minute)))
                elif spec.type == CHOICE:
                    index = widget.findData(value)
                    widget.setCurrentIndex(index if index >= 0 else 0)
                else:
                    widget.setText(str(value))

            # The registry is the source of truth for the startup entry.
            startup = self._widgets.get("start_with_windows")
            if startup is not None and IS_WINDOWS:
                startup.setChecked(is_run_at_startup())
        finally:
            self._loading = False

    def _on_changed(self, key: str, value) -> None:
        if self._loading:
            return
        self.ctx.settings.set(key, value)

        if key == "start_with_windows":
            if IS_WINDOWS:
                if not set_run_at_startup(bool(value)):
                    QMessageBox.warning(
                        self, "Startup entry",
                        "Windows refused the change to the startup registry entry. "
                        "Check the log for details.",
                    )
            else:
                log.info("start_with_windows has no effect on this platform")

        elif key == "theme":
            self.theme_changed.emit(str(value) != "light")

        elif key == "language":
            self.language_changed.emit(str(value))
            QMessageBox.information(
                self, "Language",
                "The language change applies to newly opened screens. "
                "Restart the app for a full switch.",
            )

        elif key in ("quiet_start", "quiet_end", "work_start", "work_end",
                     "work_days", "respect_work_hours", "default_interval_minutes"):
            self.schedule_changed.emit()

        elif key == "encrypt_database":
            QMessageBox.information(
                self, "Encryption",
                "Database encryption changes apply the next time the app starts.",
            )

    # -- maintenance --------------------------------------------------------
    def _restore_library(self) -> None:
        from app.health.library import seed_builtin_reminders

        created = seed_builtin_reminders(self.ctx.repo)
        if self.ctx.reminder_scheduler is not None:
            self.ctx.reminder_scheduler.sync()
        QMessageBox.information(
            self, "Reminder library",
            f"Restored {created} built-in reminder(s)." if created
            else "All built-in reminders are already present.",
        )

    def _recompute(self) -> None:
        self.ctx.repo.recompute_range(30)
        QMessageBox.information(self, "Statistics", "Recomputed the last 30 days.")

    def _delete_history(self) -> None:
        confirm = QMessageBox.question(
            self, "Delete all history",
            "This permanently deletes every session, reminder event, health check "
            "and statistic on this machine.\n\nYour reminders and settings are kept.\n\n"
            "Continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        self.ctx.repo.purge_older_than(0)
        self.ctx.repo.clear_assistant_history()
        QMessageBox.information(self, "History deleted", "All history has been removed.")
