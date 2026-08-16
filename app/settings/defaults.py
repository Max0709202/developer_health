"""Declarative definition of every user preference.

Keeping the defaults, types and help text in one table means the Settings page
can be rendered from data instead of hand-built widget by widget, and that the
same metadata validates values coming back in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple

BOOL = "bool"
INT = "int"
STR = "str"
TIME = "time"
CHOICE = "choice"


@dataclass
class SettingSpec:
    key: str
    default: Any
    type: str
    section: str
    label: str
    help: str = ""
    choices: List[Tuple[str, str]] = field(default_factory=list)
    minimum: Optional[int] = None
    maximum: Optional[int] = None
    suffix: str = ""


SETTINGS: List[SettingSpec] = [
    # -- General ------------------------------------------------------------
    SettingSpec("start_with_windows", True, BOOL, "General", "Start with Windows",
                "Launch the guardian automatically when you log in."),
    SettingSpec("start_minimised", True, BOOL, "General", "Start minimised to tray",
                "Open straight to the system tray instead of showing the dashboard."),
    SettingSpec("minimize_to_tray", True, BOOL, "General", "Close button minimises to tray",
                "Keep protecting you when the dashboard window is closed."),
    SettingSpec("theme", "dark", CHOICE, "General", "Appearance",
                "Colour theme for the dashboard and reminder windows.",
                choices=[("dark", "Dark"), ("light", "Light")]),
    SettingSpec("language", "en", CHOICE, "General", "Language",
                "Interface language. Reminder text you write yourself is never translated.",
                choices=[("en", "English"), ("ja", "日本語")]),

    # -- Reminders ----------------------------------------------------------
    SettingSpec("default_interval_minutes", 50, INT, "Reminders", "Default reminder interval",
                "Used when you create a new interval reminder.",
                minimum=5, maximum=240, suffix=" minutes"),
    SettingSpec("snooze_minutes", 10, INT, "Reminders", "Snooze length",
                "How long the Snooze button postpones a reminder.",
                minimum=1, maximum=120, suffix=" minutes"),
    SettingSpec("escalation_enabled", True, BOOL, "Reminders", "Escalate ignored reminders",
                "Repeat a reminder more firmly if you do not respond."),
    SettingSpec("escalation_minutes", 10, INT, "Reminders", "First escalation after",
                "Delay before the first follow-up of an ignored reminder.",
                minimum=2, maximum=60, suffix=" minutes"),
    SettingSpec("max_escalations", 2, INT, "Reminders", "Maximum follow-ups",
                "How many times a single reminder may escalate before giving up.",
                minimum=0, maximum=5),
    SettingSpec("auto_dismiss_minutes", 30, INT, "Reminders", "Mark as ignored after",
                "An unanswered reminder is recorded as ignored after this long.",
                minimum=5, maximum=180, suffix=" minutes"),

    # -- Notifications ------------------------------------------------------
    SettingSpec("notifications_enabled", True, BOOL, "Notifications", "Enable notifications",
                "Master switch. Tracking continues even when this is off."),
    SettingSpec("notification_style", "popup", CHOICE, "Notifications", "Notification style",
                "Windows toast is quieter; the in-app card is harder to ignore.",
                choices=[("popup", "In-app card"), ("toast", "Windows toast"),
                         ("both", "Both")]),
    SettingSpec("notification_sound", True, BOOL, "Notifications", "Play a sound",
                "A short chime with each reminder."),
    SettingSpec("suppress_when_fullscreen", True, BOOL, "Notifications",
                "Never interrupt full-screen apps",
                "Hold reminders during presentations, calls and games, then deliver "
                "them when you return."),
    SettingSpec("max_notifications_per_hour", 6, INT, "Notifications",
                "Notification budget", "Hard cap that prevents notification fatigue.",
                minimum=1, maximum=30, suffix=" per hour"),

    # -- Schedule -----------------------------------------------------------
    SettingSpec("quiet_hours_enabled", True, BOOL, "Schedule", "Quiet hours",
                "Suppress all non-critical reminders overnight."),
    SettingSpec("quiet_start", "23:00", TIME, "Schedule", "Quiet hours start"),
    SettingSpec("quiet_end", "07:00", TIME, "Schedule", "Quiet hours end"),
    SettingSpec("respect_work_hours", False, BOOL, "Schedule", "Only remind during work hours",
                "When enabled, interval reminders pause outside your working day."),
    SettingSpec("work_start", "09:00", TIME, "Schedule", "Work day starts"),
    SettingSpec("work_end", "19:00", TIME, "Schedule", "Work day ends"),
    SettingSpec("work_days", "0,1,2,3,4", STR, "Schedule", "Work days",
                "Comma separated day numbers, Monday = 0."),
    SettingSpec("sleep_start", "23:30", TIME, "Schedule", "Target sleep time",
                "Used by the evening wind-down guidance."),
    SettingSpec("sleep_end", "07:00", TIME, "Schedule", "Target wake time"),

    # -- Health check -------------------------------------------------------
    SettingSpec("health_check_enabled", True, BOOL, "Health check",
                "Show the startup health check",
                "Asked at logon, unlock and wake from sleep."),
    SettingSpec("health_check_cooldown_minutes", 180, INT, "Health check",
                "Do not ask again within",
                "Prevents the modal from reappearing after a short lock.",
                minimum=10, maximum=1440, suffix=" minutes"),
    SettingSpec("medication_tracking", True, BOOL, "Health check", "Track medication",
                "Include the medication question in the health check."),

    # -- Tracking -----------------------------------------------------------
    SettingSpec("idle_threshold_minutes", 5, INT, "Tracking", "Idle after",
                "No keyboard or mouse for this long ends the work session.",
                minimum=1, maximum=60, suffix=" minutes"),
    SettingSpec("break_detect_minutes", 3, INT, "Tracking", "Counts as a break after",
                "Time away from the machine that is recorded as a real break.",
                minimum=1, maximum=60, suffix=" minutes"),
    SettingSpec("water_target", 8, INT, "Tracking", "Daily water target",
                minimum=1, maximum=20, suffix=" glasses"),
    SettingSpec("eye_break_target", 20, INT, "Tracking", "Daily eye break target",
                minimum=1, maximum=60),
    SettingSpec("break_target", 10, INT, "Tracking", "Daily break target",
                minimum=1, maximum=40),

    # -- Assistant / privacy ------------------------------------------------
    SettingSpec("assistant_enabled", True, BOOL, "Privacy", "Enable the health assistant",
                "A fully offline, rule-based assistant. No data leaves this machine."),
    SettingSpec("encrypt_database", True, BOOL, "Privacy", "Encrypt the database",
                "Uses SQLCipher with a key protected by Windows DPAPI when available. "
                "Takes effect on next start."),
    SettingSpec("data_retention_days", 365, INT, "Privacy", "Keep history for",
                "Older records are deleted automatically.",
                minimum=7, maximum=3650, suffix=" days"),
]

SETTINGS_BY_KEY = {spec.key: spec for spec in SETTINGS}

SECTIONS = []
for _spec in SETTINGS:
    if _spec.section not in SECTIONS:
        SECTIONS.append(_spec.section)

DEFAULTS = {spec.key: spec.default for spec in SETTINGS}
