"""Create, edit, enable and delete reminders."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTime, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.database.models import Category, Kind, Priority, Reminder, RepeatType
from app.gui.theme import category_color, priority_color
from app.gui.widgets import Badge, Card, SectionTitle, button, divider
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.reminders")

CATEGORIES = [
    (Category.EYES, "Eyes"),
    (Category.MOVEMENT, "Movement"),
    (Category.POSTURE, "Posture"),
    (Category.HYDRATION, "Hydration"),
    (Category.NUTRITION, "Nutrition"),
    (Category.WRISTS, "Wrists"),
    (Category.CIRCULATION, "Circulation"),
    (Category.SLEEP, "Sleep"),
    (Category.MEDICATION, "Medication"),
    (Category.GENERAL, "General"),
]

REPEATS = [
    (RepeatType.DAILY, "Every day"),
    (RepeatType.WEEKDAYS, "Weekdays (Mon-Fri)"),
    (RepeatType.WEEKENDS, "Weekends"),
    (RepeatType.ONCE, "Once"),
]

PRIORITIES = [
    (Priority.LOW, "Low - a normal nudge"),
    (Priority.MEDIUM, "Medium - repeats if ignored"),
    (Priority.HIGH, "High - important health warning"),
]


class ReminderEditor(QDialog):
    """Modal editor for a single reminder."""

    def __init__(self, reminder: Optional[Reminder], settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.reminder = reminder or Reminder(
            interval_minutes=settings.get_int("default_interval_minutes", 50),
            time="12:00",
        )
        self.is_new = reminder is None
        self.setWindowTitle("New reminder" if self.is_new else f"Edit: {self.reminder.title}")
        self.setMinimumWidth(520)
        self._build()
        self._load()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Stand up and stretch")
        form.addRow("Title", self.title_input)

        self.description_input = QLineEdit()
        self.description_input.setPlaceholderText("Short description shown in the list")
        form.addRow("Description", self.description_input)

        self.body_input = QPlainTextEdit()
        self.body_input.setPlaceholderText(
            "You have been coding for 50 minutes.\n\n"
            "Please:\n- Stand up\n- Relax shoulders\n- Look away from the screen\n- Drink water"
        )
        self.body_input.setMinimumHeight(140)
        form.addRow("Notification text", self.body_input)

        self.kind_input = QComboBox()
        self.kind_input.addItem("Every N minutes (interval)", Kind.INTERVAL)
        self.kind_input.addItem("At a specific time", Kind.FIXED)
        self.kind_input.currentIndexChanged.connect(self._sync_kind)
        form.addRow("Type", self.kind_input)

        self.interval_input = QSpinBox()
        self.interval_input.setRange(5, 480)
        self.interval_input.setSuffix(" minutes")
        form.addRow("Interval", self.interval_input)
        self.interval_label = form.labelForField(self.interval_input)

        self.time_input = QTimeEdit()
        self.time_input.setDisplayFormat("HH:mm")
        form.addRow("Time", self.time_input)
        self.time_label = form.labelForField(self.time_input)

        self.repeat_input = QComboBox()
        for value, label in REPEATS:
            self.repeat_input.addItem(label, value)
        form.addRow("Repeat", self.repeat_input)
        self.repeat_label = form.labelForField(self.repeat_input)

        self.category_input = QComboBox()
        for value, label in CATEGORIES:
            self.category_input.addItem(label, value)
        form.addRow("Category", self.category_input)

        self.priority_input = QComboBox()
        for value, label in PRIORITIES:
            self.priority_input.addItem(label, value)
        form.addRow("Priority", self.priority_input)

        self.escalate_input = QCheckBox("Repeat more firmly if I ignore it")
        form.addRow("", self.escalate_input)

        self.enabled_input = QCheckBox(tr("Enabled"))
        form.addRow("", self.enabled_input)

        layout.addLayout(form)
        layout.addWidget(divider())

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Save).setObjectName("Primary")
        layout.addWidget(buttons)

    def _load(self) -> None:
        reminder = self.reminder
        self.title_input.setText(reminder.title)
        self.description_input.setText(reminder.description)
        self.body_input.setPlainText(reminder.body)
        self.kind_input.setCurrentIndex(0 if reminder.kind == Kind.INTERVAL else 1)
        self.interval_input.setValue(
            int(reminder.interval_minutes or self.settings.get_int("default_interval_minutes", 50))
        )
        hour, minute = (reminder.time or "12:00").split(":")[:2]
        self.time_input.setTime(QTime(int(hour), int(minute)))
        self._select(self.repeat_input, reminder.repeat_type)
        self._select(self.category_input, reminder.category)
        self._select(self.priority_input, reminder.priority)
        self.escalate_input.setChecked(reminder.escalate)
        self.enabled_input.setChecked(reminder.enabled)
        self._sync_kind()

    @staticmethod
    def _select(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _sync_kind(self) -> None:
        is_interval = self.kind_input.currentData() == Kind.INTERVAL
        for widget in (self.interval_input, self.interval_label):
            widget.setVisible(is_interval)
        for widget in (self.time_input, self.time_label, self.repeat_input, self.repeat_label):
            widget.setVisible(not is_interval)

    def _on_save(self) -> None:
        title = self.title_input.text().strip()
        if not title:
            QMessageBox.warning(self, "Title required", "Give the reminder a short title.")
            return

        reminder = self.reminder
        reminder.title = title
        reminder.description = self.description_input.text().strip()
        reminder.body = self.body_input.toPlainText().strip()
        reminder.kind = self.kind_input.currentData()
        reminder.category = self.category_input.currentData()
        reminder.priority = self.priority_input.currentData()
        reminder.escalate = self.escalate_input.isChecked()
        reminder.enabled = self.enabled_input.isChecked()

        if reminder.kind == Kind.INTERVAL:
            reminder.interval_minutes = self.interval_input.value()
            reminder.repeat_type = RepeatType.INTERVAL
            reminder.time = None
        else:
            reminder.time = self.time_input.time().toString("HH:mm")
            reminder.repeat_type = self.repeat_input.currentData()
            reminder.interval_minutes = None

        self.accept()

    def result_reminder(self) -> Reminder:
        return self.reminder


class ReminderRow(QWidget):
    """One row in the reminder list."""

    def __init__(self, reminder: Reminder, page: "RemindersPage") -> None:
        super().__init__()
        self.reminder = reminder
        self.page = page

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)

        self.toggle = QCheckBox()
        self.toggle.setChecked(reminder.enabled)
        self.toggle.setToolTip("Enable or disable")
        self.toggle.toggled.connect(self._on_toggle)
        row.addWidget(self.toggle)

        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel(reminder.title)
        title.setObjectName("H3")
        if not reminder.enabled:
            title.setStyleSheet("color: #64778c;")
        text.addWidget(title)
        subtitle = QLabel(f"{reminder.schedule_label} · {reminder.description}"
                          if reminder.description else reminder.schedule_label)
        subtitle.setObjectName("Faint")
        text.addWidget(subtitle)
        row.addLayout(text, 1)

        row.addWidget(Badge(reminder.category, category_color(reminder.category)))
        row.addWidget(Badge(reminder.priority, priority_color(reminder.priority)))
        if reminder.builtin:
            row.addWidget(Badge("built-in", "#8fa3b8"))

        row.addWidget(button("Test", self._on_test, object_name="Ghost"))
        row.addWidget(button(tr("Edit"), self._on_edit, object_name="Ghost"))
        row.addWidget(button(tr("Delete"), self._on_delete, object_name="Danger"))

    def _on_toggle(self, checked: bool) -> None:
        self.page.set_enabled(self.reminder, checked)

    def _on_edit(self) -> None:
        self.page.edit_reminder(self.reminder)

    def _on_delete(self) -> None:
        self.page.delete_reminder(self.reminder)

    def _on_test(self) -> None:
        self.page.test_reminder(self.reminder)


class RemindersPage(QWidget):
    """Reminder management screen."""

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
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
        self.layout_content = QVBoxLayout(content)
        self.layout_content.setContentsMargins(28, 26, 28, 26)
        self.layout_content.setSpacing(18)

        header = SectionTitle(
            tr("Reminders"),
            "Interval reminders follow your work session; fixed reminders follow the clock.",
            action=button(f"+  {tr('Add reminder')}", self.create_reminder, primary=True),
        )
        self.layout_content.addWidget(header)

        self.interval_card = Card()
        self.fixed_card = Card()
        self.layout_content.addWidget(self.interval_card)
        self.layout_content.addWidget(self.fixed_card)
        self.layout_content.addStretch(1)

    # -- rendering ----------------------------------------------------------
    def refresh(self) -> None:
        self._fill(self.interval_card, "Interval reminders",
                   "Timed from when you start working", Kind.INTERVAL)
        self._fill(self.fixed_card, "Scheduled reminders",
                   "Fired at a specific time of day", Kind.FIXED)

    def _fill(self, card: Card, title: str, subtitle: str, kind: str) -> None:
        while card.layout.count():
            item = card.layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        card.layout.addWidget(SectionTitle(title, subtitle))
        reminders = self.ctx.repo.list_reminders(kind=kind)
        if not reminders:
            empty = QLabel("Nothing here yet.")
            empty.setObjectName("Faint")
            card.layout.addWidget(empty)
            return
        for index, reminder in enumerate(reminders):
            if index:
                card.layout.addWidget(divider())
            card.layout.addWidget(ReminderRow(reminder, self))

    # -- operations ---------------------------------------------------------
    def create_reminder(self) -> None:
        editor = ReminderEditor(None, self.ctx.settings, self)
        if editor.exec() == QDialog.Accepted:
            self.ctx.repo.create_reminder(editor.result_reminder())
            self._after_change()

    def edit_reminder(self, reminder: Reminder) -> None:
        editor = ReminderEditor(reminder, self.ctx.settings, self)
        if editor.exec() == QDialog.Accepted:
            self.ctx.repo.update_reminder(editor.result_reminder())
            self._after_change()

    def delete_reminder(self, reminder: Reminder) -> None:
        confirm = QMessageBox.question(
            self,
            "Delete reminder",
            f"Delete '{reminder.title}'?\n\n"
            + ("This is a built-in reminder. It will come back if you reset the "
               "library from Settings." if reminder.builtin else "This cannot be undone."),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm == QMessageBox.Yes:
            self.ctx.repo.delete_reminder(reminder.id)
            self._after_change()

    def set_enabled(self, reminder: Reminder, enabled: bool) -> None:
        self.ctx.repo.set_reminder_enabled(reminder.id, enabled)
        reminder.enabled = enabled
        self._after_change(refresh_ui=False)

    def test_reminder(self, reminder: Reminder) -> None:
        if self.ctx.notifier is not None:
            self.ctx.notifier.notify(reminder)

    def _after_change(self, refresh_ui: bool = True) -> None:
        if self.ctx.reminder_scheduler is not None:
            self.ctx.reminder_scheduler.sync()
        if refresh_ui:
            self.refresh()
