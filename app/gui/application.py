"""Application composition root.

Builds every component, wires them together and owns the lifecycle.  Two
threading rules are enforced here and nowhere else:

* Windows session events arrive on the message-pump thread, and reminders fire
  on an APScheduler worker thread.  Both are re-emitted as Qt signals so all
  widget work happens on the GUI thread.
* Nothing below :mod:`app.gui` ever imports Qt, so the domain layer stays
  testable without a display.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from app.database.models import ActivityKind, Priority
from app.database.repository import Repository
from app.gui.context import AppContext
from app.gui.main_window import MainWindow
from app.gui.reminder_popup import PopupStack
from app.gui.startup_check import StartupHealthCheckDialog
from app.gui.theme import apply_theme
from app.gui.tray import TrayIcon
from app.health.assistant import HealthAssistant
from app.health.library import seed_builtin_reminders
from app.health.session import (
    BREAK_DETECTED,
    SESSION_ENDED,
    SESSION_STARTED,
    STARTUP_CHECK_DUE,
    WorkSessionTracker,
)
from app.notifications.manager import NotificationManager
from app.scheduler.jobs import ReminderScheduler
from app.scheduler.service import SchedulerService
from app.settings.manager import SettingsManager
from app.utils import i18n
from app.utils.icons import ensure_icons, load_icon
from app.utils.logging_setup import get_logger
from app.utils.win_integration import SessionMonitor, set_run_at_startup

log = get_logger("app")


class Bridge(QObject):
    """Marshals events from worker threads onto the GUI thread."""

    notification = Signal(object)
    session_event = Signal(str, object)
    system_event = Signal(str)
    startup_check = Signal(str)


class GuardianApp(QObject):
    """Owns every subsystem for the lifetime of the process."""

    def __init__(self, qapp: QApplication, start_minimised: bool = False) -> None:
        super().__init__()
        self.qapp = qapp
        self.start_minimised = start_minimised
        self._health_check_open = False
        self._shutting_down = False
        self._pause_until: Optional[datetime] = None

        # -- domain ---------------------------------------------------------
        self.repo = Repository()
        self.settings = SettingsManager(self.repo)
        seed_builtin_reminders(self.repo)
        i18n.set_language(self.settings.language())

        # -- presentation ---------------------------------------------------
        apply_theme(self.qapp, self.settings.is_dark())
        ensure_icons()
        self.icon: QIcon = load_icon()
        self.qapp.setWindowIcon(self.icon)

        self.bridge = Bridge()
        self.ctx = AppContext(repo=self.repo, settings=self.settings)

        # -- services -------------------------------------------------------
        self.scheduler = SchedulerService()
        self.tracker = WorkSessionTracker(
            self.repo,
            idle_threshold_seconds=self.settings.get_int("idle_threshold_minutes", 5) * 60,
            break_seconds=self.settings.get_int("break_detect_minutes", 3) * 60,
        )
        self.notifier = NotificationManager(
            self.repo, self.settings, scheduler=self.scheduler, tracker=self.tracker
        )
        self.reminder_scheduler = ReminderScheduler(
            self.scheduler, self.repo, self.settings, self.notifier, self.tracker
        )
        self.assistant = HealthAssistant(self.repo, self.tracker)
        self.session_monitor = SessionMonitor(self.bridge.system_event.emit)

        self.ctx.tracker = self.tracker
        self.ctx.notifier = self.notifier
        self.ctx.scheduler = self.scheduler
        self.ctx.reminder_scheduler = self.reminder_scheduler
        self.ctx.assistant = self.assistant

        # -- UI -------------------------------------------------------------
        self.popups = PopupStack(self._on_popup_response, self.settings)
        self.window = MainWindow(self.ctx, self.icon)
        self.tray = TrayIcon(self.icon, self.window)

        self._wire()

    # =======================================================================
    # Wiring
    # =======================================================================
    def _wire(self) -> None:
        # Worker threads -> GUI thread.
        self.bridge.notification.connect(self._present_notification, Qt.QueuedConnection)
        self.bridge.system_event.connect(self._on_system_event, Qt.QueuedConnection)
        self.bridge.session_event.connect(self._on_session_event, Qt.QueuedConnection)
        self.bridge.startup_check.connect(self.show_health_check, Qt.QueuedConnection)

        self.notifier.set_presenter(self.bridge.notification.emit)
        self.tracker.add_listener(
            lambda event, payload: self.bridge.session_event.emit(event, payload)
        )
        self.reminder_scheduler.set_change_callback(self._on_schedule_changed)

        # Tray.
        self.tray.open_dashboard.connect(self.show_dashboard)
        self.tray.health_check.connect(lambda: self.show_health_check("manual"))
        self.tray.take_break.connect(self._on_manual_break)
        self.tray.pause_requested.connect(self._on_pause_requested)
        self.tray.quit_requested.connect(self.quit)

        # Window.
        self.window.health_check_requested.connect(lambda: self.show_health_check("manual"))
        self.window.theme_changed.connect(self._on_theme_changed)
        self.window.close_to_tray.connect(self._on_close_to_tray)

        settings_page = self.window.pages["settings"]
        settings_page.language_changed.connect(self._on_language_changed)

        self.settings.subscribe(self._on_setting_changed)

    # =======================================================================
    # Startup / shutdown
    # =======================================================================
    def start(self) -> None:
        log.info("Starting Developer Health Guardian")

        if self.settings.get_bool("start_with_windows"):
            set_run_at_startup(True)

        self.scheduler.start()
        self.reminder_scheduler.install_maintenance_jobs()
        self.tracker.start(source="startup")
        self.reminder_scheduler.sync(anchor=datetime.now())

        if not self.session_monitor.start():
            log.info("Falling back to input-activity detection only")

        self.tray.show()
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("No system tray on this desktop - showing the window instead")
            self.start_minimised = False

        if self.start_minimised or self.settings.get_bool("start_minimised"):
            self.tray.message(
                "Developer Health Guardian",
                "Running in the background. Your work session has started.",
            )
        else:
            self.show_dashboard()

        # Give the desktop a moment to settle before the first modal.
        if self.settings.get_bool("health_check_enabled"):
            if not self.repo.had_health_check_recently(
                self.settings.get_int("health_check_cooldown_minutes", 180)
            ):
                QTimer.singleShot(1500, lambda: self.show_health_check("startup"))

        self._summary_timer = QTimer(self)
        self._summary_timer.timeout.connect(self._update_tray_summary)
        self._summary_timer.start(60_000)
        self._update_tray_summary()

    def quit(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        log.info("Shutting down")
        try:
            self.popups.close_all()
            self.session_monitor.stop()
            self.tracker.stop()
            self.scheduler.shutdown(wait=False)
            self.repo.recompute_day()
            self.repo.db.close()
        except Exception:  # pragma: no cover
            log.exception("Error during shutdown")
        finally:
            self.tray.hide()
            self.window.allow_close()
            self.qapp.quit()

    # =======================================================================
    # Notifications
    # =======================================================================
    def _present_notification(self, payload) -> None:
        """Runs on the GUI thread - safe to create widgets."""
        try:
            self.popups.present(payload)
        except Exception:  # pragma: no cover
            log.exception("Could not present the reminder card")
            self.tray.message(payload.title, payload.message)

    def _on_popup_response(self, event_id: int, action: str) -> None:
        self.notifier.respond(event_id, action)
        if action == "done":
            self.reminder_scheduler.on_break_taken()
        self.window.pages["dashboard"].refresh()
        self._update_tray_summary()

    # =======================================================================
    # Session events
    # =======================================================================
    def _on_system_event(self, event: str) -> None:
        """Windows lock/unlock/logon/resume, already on the GUI thread."""
        log.info("System event: %s", event)
        self.tracker.handle_system_event(event)

    def _on_session_event(self, event: str, payload) -> None:
        if event == SESSION_STARTED:
            self.reminder_scheduler.on_session_started()
            self.notifier.flush_deferred()
        elif event == SESSION_ENDED:
            self.repo.recompute_day()
        elif event == BREAK_DETECTED:
            self.reminder_scheduler.on_break_taken()
        elif event == "resume_notifications":
            self._on_pause_requested(0)
        elif event == STARTUP_CHECK_DUE:
            if self.settings.get_bool("health_check_enabled"):
                self.show_health_check(str(payload or "unlock"))

        if event in (SESSION_STARTED, SESSION_ENDED, BREAK_DETECTED):
            self.window.pages["dashboard"].refresh()
            self._update_tray_summary()

    # =======================================================================
    # Health check
    # =======================================================================
    def show_health_check(self, trigger: str = "startup") -> None:
        if self._health_check_open:
            return
        self._health_check_open = True
        try:
            dialog = StartupHealthCheckDialog(
                self.repo,
                trigger=trigger,
                medication_tracking=self.settings.get_bool("medication_tracking", True),
            )
            dialog.remind_later.connect(self._schedule_medication_reminder)
            dialog.exec()
        except Exception:  # pragma: no cover
            log.exception("Health check dialog failed")
        finally:
            self._health_check_open = False
            self.window.pages["dashboard"].refresh()
            self._update_tray_summary()

    def _schedule_medication_reminder(self) -> None:
        from app.database.models import Category, Reminder

        reminder = Reminder(
            id=0,
            title="Medication reminder",
            body="You asked to be reminded about your medication.\n\n"
                 "Please take it now if you have not already.",
            category=Category.MEDICATION,
            priority=Priority.HIGH,
            escalate=False,
        )
        self.scheduler.schedule_once(
            job_id="medication-followup",
            run_at=datetime.now() + timedelta(minutes=30),
            func=self.notifier.notify,
            args=(reminder,),
            name="Medication follow-up",
        )
        log.info("Medication follow-up scheduled in 30 minutes")

    # =======================================================================
    # Tray actions
    # =======================================================================
    def show_dashboard(self) -> None:
        self.window.present()

    def _on_close_to_tray(self) -> None:
        self.tray.message(
            "Still protecting you",
            "Developer Health Guardian keeps running in the tray. "
            "Right-click the icon to quit.",
            4,
        )

    def _on_manual_break(self) -> None:
        self.repo.log_activity(ActivityKind.BREAK, note="tray")
        self.tracker.register_break(log_activity=False)
        self.reminder_scheduler.on_break_taken()
        self.window.pages["dashboard"].refresh()
        self._update_tray_summary()

    def _on_pause_requested(self, minutes: int) -> None:
        self.scheduler.cancel("resume-notifications")
        if minutes <= 0:
            self._pause_until = None
            self.settings.set("notifications_enabled", True)
            self.tray.set_paused(False)
            log.info("Reminders resumed")
            return

        self._pause_until = datetime.now() + timedelta(minutes=minutes)
        self.settings.set("notifications_enabled", False)
        self.scheduler.schedule_once(
            job_id="resume-notifications",
            run_at=self._pause_until,
            func=lambda: self.bridge.session_event.emit("resume_notifications", None),
            name="Resume reminders",
        )
        self.tray.set_paused(True, self._pause_until.strftime("%H:%M"))
        log.info("Reminders paused until %s", self._pause_until.strftime("%H:%M"))

    # =======================================================================
    # Settings reactions
    # =======================================================================
    def _on_setting_changed(self, key: str, value) -> None:
        if key == "notifications_enabled" and value:
            self._pause_until = None
            self.tray.set_paused(False)
        elif key == "idle_threshold_minutes":
            self.tracker.idle_threshold = int(value) * 60
        elif key == "break_detect_minutes":
            self.tracker.break_seconds = int(value) * 60

    def _on_theme_changed(self, dark: bool) -> None:
        apply_theme(self.qapp, dark)
        self.window.refresh_all()

    def _on_language_changed(self, code: str) -> None:
        i18n.set_language(code)

    def _on_schedule_changed(self) -> None:
        page = self.window.pages.get("dashboard")
        if page is not None:
            page.refresh()

    # =======================================================================
    # Tray summary
    # =======================================================================
    def _update_tray_summary(self) -> None:
        try:
            stats = self.repo.get_daily_stats()
            upcoming = self.reminder_scheduler.next_reminder()
            summary = (
                f"{stats.usage_label} today · score {stats.health_score}\n"
                f"Breaks {stats.breaks_taken} · water {stats.water_glasses}"
            )
            if upcoming:
                summary += f"\nNext: {upcoming[0]} at {upcoming[1].strftime('%H:%M')}"
            self.tray.set_summary(summary)
        except Exception:  # pragma: no cover
            log.debug("Tray summary update failed", exc_info=True)

    # =======================================================================
    # Errors
    # =======================================================================
    def report_fatal(self, message: str) -> None:
        QMessageBox.critical(None, "Developer Health Guardian", message)
