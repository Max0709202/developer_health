"""Main dashboard window with sidebar navigation."""

from __future__ import annotations

from typing import Dict

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.gui.assistant_page import AssistantPage
from app.gui.dashboard_page import DashboardPage
from app.gui.knowledge_page import KnowledgePage
from app.gui.reminders_page import RemindersPage
from app.gui.settings_page import SettingsPage
from app.gui.stats_page import StatsPage
from app.utils.i18n import tr
from app.utils.logging_setup import get_logger

log = get_logger("gui.window")

NAV_ITEMS = [
    ("dashboard", "◉", "Dashboard"),
    ("reminders", "⏰", "Reminders"),
    ("stats", "📈", "Statistics"),
    ("knowledge", "📚", "Knowledge"),
    ("assistant", "💬", "Assistant"),
    ("settings", "⚙", "Settings"),
]


class MainWindow(QWidget):
    """Shell around the six pages.  Closing it hides to the tray."""

    health_check_requested = Signal()
    theme_changed = Signal(bool)
    close_to_tray = Signal()

    def __init__(self, ctx, icon: QIcon) -> None:
        super().__init__()
        self.ctx = ctx
        self.pages: Dict[str, QWidget] = {}
        self._allow_close = False

        self.setWindowTitle("Developer Health Guardian")
        self.setWindowIcon(icon)
        self.resize(1180, 780)
        self.setMinimumSize(QSize(940, 620))
        self._build()

    # -- construction -------------------------------------------------------
    def _build(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._sidebar())

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        self.pages["dashboard"] = DashboardPage(self.ctx)
        self.pages["reminders"] = RemindersPage(self.ctx)
        self.pages["stats"] = StatsPage(self.ctx)
        self.pages["knowledge"] = KnowledgePage(self.ctx)
        self.pages["assistant"] = AssistantPage(self.ctx)
        self.pages["settings"] = SettingsPage(self.ctx)

        for key, _icon, _label in NAV_ITEMS:
            self.stack.addWidget(self.pages[key])

        dashboard = self.pages["dashboard"]
        dashboard.health_check_requested.connect(self.health_check_requested.emit)
        dashboard.reminders_page_requested.connect(lambda: self.show_page("reminders"))

        settings_page = self.pages["settings"]
        settings_page.theme_changed.connect(self.theme_changed.emit)
        settings_page.schedule_changed.connect(self._on_schedule_changed)

        self.show_page("dashboard")

    def _sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 20, 14, 16)
        layout.setSpacing(6)

        brand = QLabel("Developer\nHealth Guardian")
        brand.setObjectName("H3")
        brand.setContentsMargins(8, 0, 0, 10)
        layout.addWidget(brand)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for index, (key, icon, label) in enumerate(NAV_ITEMS):
            item = QPushButton(f"  {icon}   {tr(label)}")
            item.setObjectName("NavButton")
            item.setCheckable(True)
            item.setCursor(Qt.PointingHandCursor)
            item.clicked.connect(lambda _checked=False, k=key: self.show_page(k))
            self.nav_group.addButton(item, index)
            layout.addWidget(item)

        layout.addStretch(1)

        self.status_label = QLabel()
        self.status_label.setObjectName("Faint")
        self.status_label.setWordWrap(True)
        self.status_label.setContentsMargins(8, 0, 0, 0)
        layout.addWidget(self.status_label)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.update_status)
        self._status_timer.start(30_000)
        return sidebar

    # -- navigation ---------------------------------------------------------
    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        index = [item[0] for item in NAV_ITEMS].index(key)
        self.stack.setCurrentIndex(index)
        button = self.nav_group.button(index)
        if button is not None:
            button.setChecked(True)

        page = self.pages[key]
        if hasattr(page, "refresh"):
            page.refresh()
        self.update_status()

    def refresh_all(self) -> None:
        for page in self.pages.values():
            if hasattr(page, "refresh"):
                try:
                    page.refresh()
                except Exception:  # pragma: no cover
                    log.exception("Page refresh failed")
        self.update_status()

    def update_status(self) -> None:
        if not self.isVisible():
            return
        try:
            stats = self.ctx.repo.get_daily_stats()
            self.status_label.setText(
                f"Today: {stats.usage_label} · score {stats.health_score}"
            )
        except Exception:  # pragma: no cover
            self.status_label.setText("")

    def _on_schedule_changed(self) -> None:
        if self.ctx.reminder_scheduler is not None:
            self.ctx.reminder_scheduler.sync()
        self.pages["dashboard"].refresh()

    # -- window behaviour ---------------------------------------------------
    def present(self) -> None:
        """Bring the window to the front from the tray."""
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.refresh_all()

    def allow_close(self) -> None:
        self._allow_close = True

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._allow_close or not self.ctx.settings.get_bool("minimize_to_tray", True):
            event.accept()
            return
        event.ignore()
        self.hide()
        self.close_to_tray.emit()
