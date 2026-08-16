"""Developer Health Guardian - application entry point.

Usage
-----
    python main.py                 start normally
    python main.py --minimised     start straight to the system tray
    python main.py --debug         verbose logging
    python main.py --seed-demo     fill the database with example data

The process intentionally keeps running when every window is closed: the tray
icon and the scheduler are the product, the dashboard is just a view onto it.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
from pathlib import Path

# Allow ``python main.py`` from anywhere without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import __app_id__, __app_name__, __version__  # noqa: E402


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="developer-health-guardian", description=__doc__)
    parser.add_argument("--minimised", "--minimized", dest="minimised", action="store_true",
                        help="start hidden in the system tray")
    parser.add_argument("--debug", action="store_true", help="enable debug logging")
    parser.add_argument("--data-dir", help="override the data directory")
    parser.add_argument("--no-single-instance", action="store_true",
                        help="allow more than one copy to run (development only)")
    parser.add_argument("--seed-demo", action="store_true",
                        help="populate the database with two weeks of example data and exit")
    parser.add_argument("--version", action="version", version=f"{__app_name__} {__version__}")
    return parser.parse_args(argv)


def install_excepthook(log: logging.Logger) -> None:
    """Log unhandled exceptions instead of dying silently in a windowed build."""

    def hook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        log.critical(
            "Unhandled exception:\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )

    sys.excepthook = hook


def configure_windows_app_id() -> None:
    """Give Windows a stable AppUserModelID.

    Without this the taskbar groups the app under ``python.exe`` and toast
    notifications are attributed to Python rather than to the guardian.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(__app_id__)
    except Exception:  # pragma: no cover
        pass


def main(argv=None) -> int:
    args = parse_args(argv)

    if args.data_dir:
        os.environ["DHG_DATA_DIR"] = args.data_dir

    from app.utils.logging_setup import setup_logging

    log = setup_logging(level=logging.DEBUG if args.debug else logging.INFO)
    install_excepthook(log)
    log.info("%s %s starting (python %s)", __app_name__, __version__,
             sys.version.split()[0])

    if args.seed_demo:
        from scripts.seed_example_db import seed

        seed()
        return 0

    if not args.no_single_instance:
        from app.utils.single_instance import hold_single_instance

        if not hold_single_instance(__app_id__):
            log.warning("Another instance is already running - exiting")
            _notify_already_running()
            return 0

    configure_windows_app_id()

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        sys.stderr.write(
            "PySide6 is not installed.\n"
            "Install the dependencies first:\n\n    pip install -r requirements.txt\n"
        )
        return 2

    qapp = QApplication(sys.argv)
    qapp.setApplicationName(__app_name__)
    qapp.setApplicationVersion(__version__)
    qapp.setOrganizationName(__app_name__)
    # The tray icon keeps the app alive after the dashboard is closed.
    qapp.setQuitOnLastWindowClosed(False)

    from app.gui.application import GuardianApp

    try:
        guardian = GuardianApp(qapp, start_minimised=args.minimised)
        guardian.start()
    except Exception:
        log.exception("Startup failed")
        _report_startup_failure()
        return 1

    return qapp.exec()


def _notify_already_running() -> None:
    """Best-effort notice that the guardian is already protecting the user."""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.information(
            None,
            __app_name__,
            "Developer Health Guardian is already running.\n\n"
            "Look for the shield icon in the system tray.",
        )
        del app
    except Exception:
        sys.stderr.write("Developer Health Guardian is already running.\n")


def _report_startup_failure() -> None:
    from app.utils.paths import log_dir

    message = (
        "Developer Health Guardian could not start.\n\n"
        f"See the log for details:\n{log_dir() / 'guardian.log'}"
    )
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, __app_name__, message)
        del app
    except Exception:
        sys.stderr.write(message + "\n")


if __name__ == "__main__":
    sys.exit(main())
