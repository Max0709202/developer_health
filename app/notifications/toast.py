"""Windows toast notification backends.

Three tiers, tried in order:

1. ``windows-toasts`` - real WinRT toasts with buttons and activation
   callbacks.  This is the modern, supported path on Windows 10/11.
2. ``win10toast`` - older library, text only.
3. A null backend that reports failure so the caller falls back to the
   in-app notification card.

The caller always has the in-app card available, so a missing toast library
degrades the experience rather than breaking it.
"""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from app.utils.logging_setup import get_logger

log = get_logger("toast")

# (action_id, label) pairs rendered as toast buttons.
Button = Tuple[str, str]


class ToastBackend:
    name = "null"
    available = False

    def show(
        self,
        title: str,
        body: str,
        buttons: Optional[List[Button]] = None,
        on_action: Optional[Callable[[str], None]] = None,
        priority: str = "low",
    ) -> bool:
        return False


class WindowsToastsBackend(ToastBackend):
    """Backend built on the ``windows-toasts`` package (WinRT)."""

    name = "windows-toasts"

    def __init__(self, app_id: str = "Developer Health Guardian") -> None:
        self.app_id = app_id
        self._toaster = None
        self._module = None
        self.available = self._initialise()

    def _initialise(self) -> bool:
        try:
            import windows_toasts
        except ImportError:
            return False
        try:
            self._module = windows_toasts
            # WindowsToaster registers the AUMID used for the toast's app name.
            self._toaster = windows_toasts.WindowsToaster(self.app_id)
            log.info("Toast backend: windows-toasts")
            return True
        except Exception:
            log.info("windows-toasts is installed but could not initialise", exc_info=True)
            return False

    def show(self, title, body, buttons=None, on_action=None, priority="low") -> bool:
        if not self.available:
            return False
        try:
            toast = self._module.Toast()
            toast.text_fields = [title, body]
            if hasattr(self._module, "ToastDuration"):
                toast.duration = (
                    self._module.ToastDuration.Long
                    if priority == "high"
                    else self._module.ToastDuration.Short
                )
            for action_id, label in buttons or []:
                try:
                    toast.AddAction(self._module.ToastButton(label, arguments=action_id))
                except Exception:
                    break  # older builds without button support: text-only toast

            if on_action is not None:
                def _activated(event) -> None:
                    argument = getattr(event, "arguments", "") or ""
                    on_action(argument or "open")

                toast.on_activated = _activated

            self._toaster.show_toast(toast)
            return True
        except Exception:
            log.debug("windows-toasts delivery failed", exc_info=True)
            return False


class Win10ToastBackend(ToastBackend):
    """Legacy fallback: text-only balloon via ``win10toast``."""

    name = "win10toast"

    def __init__(self) -> None:
        self._notifier = None
        self.available = self._initialise()

    def _initialise(self) -> bool:
        try:
            from win10toast import ToastNotifier
        except ImportError:
            return False
        try:
            self._notifier = ToastNotifier()
            log.info("Toast backend: win10toast")
            return True
        except Exception:
            return False

    def show(self, title, body, buttons=None, on_action=None, priority="low") -> bool:
        if not self.available:
            return False
        try:
            from app.utils.paths import icon_path

            icon = icon_path()
            self._notifier.show_toast(
                title,
                body,
                icon_path=str(icon) if icon.exists() else None,
                duration=10 if priority == "high" else 5,
                threaded=True,
            )
            return True
        except Exception:
            log.debug("win10toast delivery failed", exc_info=True)
            return False


def create_toast_backend(app_id: str = "Developer Health Guardian") -> ToastBackend:
    """Return the best available toast backend for this machine."""
    import sys

    if sys.platform != "win32":
        return ToastBackend()
    for factory in (lambda: WindowsToastsBackend(app_id), Win10ToastBackend):
        backend = factory()
        if backend.available:
            return backend
    log.info("No Windows toast backend available - using in-app cards only")
    return ToastBackend()
