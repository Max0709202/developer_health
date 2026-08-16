"""Windows integration layer.

Everything platform specific lives here so the rest of the application can be
developed and unit-tested on any OS.  Each helper degrades gracefully: on a
non-Windows machine the functions return safe defaults instead of raising.

Provided capabilities
---------------------
* run-at-startup registration (``HKCU\\...\\CurrentVersion\\Run``)
* user idle time (``GetLastInputInfo``)
* full-screen / presentation detection (so we never cover a demo or a game)
* session notifications: lock, unlock, logon, resume-from-sleep
* DPAPI wrappers used to protect the database encryption key
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from typing import Callable, Optional

from app.utils.logging_setup import get_logger

log = get_logger("win")

IS_WINDOWS = sys.platform == "win32"

# ``ctypes.wintypes`` cannot even be imported on POSIX, so every structure
# that depends on it is defined only when we are actually on Windows.
if IS_WINDOWS:  # pragma: no cover - exercised on Windows only
    from ctypes import wintypes

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "DeveloperHealthGuardian"

# --- Session / power message constants -------------------------------------
WM_WTSSESSION_CHANGE = 0x02B1
WM_POWERBROADCAST = 0x0218
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_DESTROY = 0x0002

WTS_SESSION_LOGON = 0x5
WTS_SESSION_LOGOFF = 0x6
WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
WTS_REMOTE_CONNECT = 0x3
WTS_REMOTE_DISCONNECT = 0x4

PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012

NOTIFY_FOR_THIS_SESSION = 0

# Event names emitted by SessionMonitor.
EVENT_LOGON = "logon"
EVENT_LOGOFF = "logoff"
EVENT_LOCK = "lock"
EVENT_UNLOCK = "unlock"
EVENT_SUSPEND = "suspend"
EVENT_RESUME = "resume"
EVENT_SHUTDOWN = "shutdown"


# ---------------------------------------------------------------------------
# Run at startup
# ---------------------------------------------------------------------------
def set_run_at_startup(enabled: bool, command: Optional[str] = None) -> bool:
    """Create or remove the per-user startup entry.  Returns success."""
    if not IS_WINDOWS:
        log.debug("set_run_at_startup(%s) ignored on %s", enabled, sys.platform)
        return False
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows always ships winreg
        return False

    from app.utils.paths import executable_path

    command = command or executable_path()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_ALL_ACCESS) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, command)
                log.info("Registered startup entry: %s", command)
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                    log.info("Removed startup entry")
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        log.exception("Could not update the startup registry entry")
        return False


def is_run_at_startup() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return bool(value)
    except (OSError, ImportError):
        return False


# ---------------------------------------------------------------------------
# Idle time
# ---------------------------------------------------------------------------
class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def get_idle_seconds() -> float:
    """Seconds since the last keyboard or mouse input.

    Uses ``GetLastInputInfo`` which is virtually free (a single syscall), so it
    is safe to poll every few seconds.  Falls back to ``pyautogui`` mouse
    position tracking on other platforms, and to 0.0 if nothing is available.
    """
    if IS_WINDOWS:
        try:
            info = _LastInputInfo()
            info.cbSize = ctypes.sizeof(info)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
                millis = ctypes.windll.kernel32.GetTickCount() - info.dwTime
                return max(0.0, millis / 1000.0)
        except Exception:  # pragma: no cover - defensive
            log.debug("GetLastInputInfo failed", exc_info=True)
        return 0.0
    return _idle_seconds_fallback()


_last_pos = None
_last_pos_change = 0.0


def _idle_seconds_fallback() -> float:
    """Cross-platform approximation based on mouse movement (pyautogui)."""
    global _last_pos, _last_pos_change
    import time

    try:
        import pyautogui

        pos = pyautogui.position()
    except Exception:
        return 0.0
    now = time.monotonic()
    if pos != _last_pos:
        _last_pos = pos
        _last_pos_change = now
    return max(0.0, now - _last_pos_change)


# ---------------------------------------------------------------------------
# Full-screen detection
# ---------------------------------------------------------------------------
if IS_WINDOWS:  # pragma: no cover - exercised on Windows only

    class _MonitorInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


MONITOR_DEFAULTTONEAREST = 2
QUERY_USER_NOTIFICATION_STATE_OK = {1, 5}  # NOT_PRESENT, ACCEPTS_NOTIFICATIONS


def is_fullscreen_app_active() -> bool:
    """True when the foreground window covers an entire monitor.

    Used to hold reminders back during presentations, video calls and games -
    interrupting those is the fastest way to get an app uninstalled.
    """
    if not IS_WINDOWS:
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        # The desktop and the shell tray are always "full screen"; ignore them.
        if hwnd in (user32.GetDesktopWindow(), user32.GetShellWindow()):
            return False

        rect = wintypes.RECT()  # noqa: F821 - Windows-only branch
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False

        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        info = _MonitorInfo()
        info.cbSize = ctypes.sizeof(_MonitorInfo)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False

        m = info.rcMonitor
        return (
            rect.left <= m.left
            and rect.top <= m.top
            and rect.right >= m.right
            and rect.bottom >= m.bottom
        )
    except Exception:  # pragma: no cover - defensive
        log.debug("Full-screen probe failed", exc_info=True)
        return False


def is_presentation_mode() -> bool:
    """True when Windows itself says notifications should be suppressed.

    Covers Focus Assist, presentation mode and full-screen exclusive apps.
    """
    if not IS_WINDOWS:
        return False
    try:
        state = ctypes.c_int()
        hr = ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        if hr != 0:
            return False
        return state.value not in QUERY_USER_NOTIFICATION_STATE_OK
    except Exception:
        return False


def should_suppress_popup() -> bool:
    """Combined check used by the notification manager before showing UI."""
    return is_fullscreen_app_active() or is_presentation_mode()


# ---------------------------------------------------------------------------
# DPAPI - used to protect the database key at rest
# ---------------------------------------------------------------------------
def _blob(data: bytes):
    """Build a DATA_BLOB plus the buffer it points at.

    The caller must keep the returned buffer alive for as long as the blob is
    in use - ctypes does not take a reference to it through the cast.
    """
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def dpapi_available() -> bool:
    return IS_WINDOWS


def dpapi_protect(data: bytes, description: str = "DHG") -> Optional[bytes]:
    """Encrypt ``data`` so only the current Windows user can read it back."""
    if not IS_WINDOWS:
        return None
    try:
        blob_in, _keepalive = _blob(data)
        blob_out = _DataBlob()
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(blob_in), description, None, None, None, 0, ctypes.byref(blob_out)
        )
        if not ok:
            return None
        result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)
        return result
    except Exception:
        log.debug("CryptProtectData failed", exc_info=True)
        return None


def dpapi_unprotect(data: bytes) -> Optional[bytes]:
    if not IS_WINDOWS:
        return None
    try:
        blob_in, _keepalive = _blob(data)
        blob_out = _DataBlob()
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        )
        if not ok:
            return None
        result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)
        return result
    except Exception:
        log.debug("CryptUnprotectData failed", exc_info=True)
        return None


# ---------------------------------------------------------------------------
# Session monitor
# ---------------------------------------------------------------------------
class SessionMonitor:
    """Watches Windows for lock/unlock/logon/resume events.

    A hidden message-only window is created on a dedicated thread and
    registered for session notifications.  ``callback`` is invoked from that
    thread with one of the ``EVENT_*`` constants, so consumers must marshal
    onto the UI thread themselves (the Qt adapter does this with a signal).
    """

    def __init__(self, callback: Callable[[str], None]) -> None:
        self._callback = callback
        self._thread: Optional[threading.Thread] = None
        self._hwnd = None
        self._running = False
        self._class_name = f"DHGSessionMonitor_{os.getpid()}"

    @property
    def supported(self) -> bool:
        if not IS_WINDOWS:
            return False
        try:
            import win32gui  # noqa: F401
        except ImportError:
            return False
        return True

    def start(self) -> bool:
        if not self.supported:
            log.info("Session monitor unavailable (needs Windows + pywin32)")
            return False
        if self._running:
            return True
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="dhg-session-monitor", daemon=True
        )
        self._thread.start()
        log.info("Session monitor started")
        return True

    def stop(self) -> None:
        self._running = False
        if self._hwnd:
            try:
                import win32api
                import win32con

                win32api.PostMessage(self._hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:  # pragma: no cover
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    # -- internals ----------------------------------------------------------
    def _run(self) -> None:  # pragma: no cover - requires a Windows desktop
        try:
            import win32api
            import win32con
            import win32gui
            import win32ts
        except ImportError:
            return

        try:
            wc = win32gui.WNDCLASS()
            wc.hInstance = win32api.GetModuleHandle(None)
            wc.lpszClassName = self._class_name
            wc.lpfnWndProc = self._wnd_proc
            class_atom = win32gui.RegisterClass(wc)

            self._hwnd = win32gui.CreateWindow(
                class_atom, "DHG Session Monitor", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None
            )
            win32ts.WTSRegisterSessionNotification(self._hwnd, NOTIFY_FOR_THIS_SESSION)
            win32gui.PumpMessages()
        except Exception:
            log.exception("Session monitor thread crashed")
        finally:
            try:
                if self._hwnd:
                    win32ts.WTSUnRegisterSessionNotification(self._hwnd)
                win32gui.UnregisterClass(self._class_name, None)
            except Exception:
                pass
            self._hwnd = None

    def _wnd_proc(self, hwnd, msg, wparam, lparam):  # pragma: no cover
        import win32con
        import win32gui

        if msg == WM_WTSSESSION_CHANGE:
            mapping = {
                WTS_SESSION_LOGON: EVENT_LOGON,
                WTS_SESSION_LOGOFF: EVENT_LOGOFF,
                WTS_SESSION_LOCK: EVENT_LOCK,
                WTS_SESSION_UNLOCK: EVENT_UNLOCK,
                WTS_REMOTE_CONNECT: EVENT_UNLOCK,
                WTS_REMOTE_DISCONNECT: EVENT_LOCK,
            }
            event = mapping.get(wparam)
            if event:
                self._emit(event)
        elif msg == WM_POWERBROADCAST:
            if wparam in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                self._emit(EVENT_RESUME)
            elif wparam == PBT_APMSUSPEND:
                self._emit(EVENT_SUSPEND)
        elif msg in (WM_QUERYENDSESSION, WM_ENDSESSION):
            self._emit(EVENT_SHUTDOWN)
        elif msg == win32con.WM_CLOSE:
            win32gui.DestroyWindow(hwnd)
            return 0
        elif msg == WM_DESTROY:
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _emit(self, event: str) -> None:
        log.info("Windows session event: %s", event)
        try:
            self._callback(event)
        except Exception:  # pragma: no cover - never kill the message pump
            log.exception("Session callback raised for event %s", event)
