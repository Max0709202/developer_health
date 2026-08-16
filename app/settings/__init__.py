"""User preferences, persisted in the ``settings`` table."""

from app.settings.manager import SettingsManager, get_settings

__all__ = ["SettingsManager", "get_settings"]
