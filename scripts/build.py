"""Build a standalone Windows executable with PyInstaller.

    python -m scripts.build              one-file build (default)
    python -m scripts.build --onedir     faster start-up, folder layout
    python -m scripts.build --clean      remove build/ and dist/ first

Produces ``dist/DeveloperHealthGuardian.exe``.  The build is windowed
(``--noconsole``): a health app that flashes a console window on every login
is not a health app anyone keeps installed.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import __app_name__, __version__  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NAME = "DeveloperHealthGuardian"
ENTRY = ROOT / "main.py"
ICON = ROOT / "resources" / "icons" / "app.ico"

# Qt and APScheduler resolve parts of themselves at runtime, so PyInstaller's
# static analysis needs help finding these.
HIDDEN_IMPORTS = [
    "apscheduler.schedulers.background",
    "apscheduler.triggers.cron",
    "apscheduler.triggers.date",
    "apscheduler.triggers.interval",
    "apscheduler.executors.pool",
    "apscheduler.jobstores.memory",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
]

WINDOWS_HIDDEN_IMPORTS = [
    "win32api",
    "win32con",
    "win32event",
    "win32gui",
    "win32ts",
    "winerror",
    "windows_toasts",
]

# Trimming these keeps the executable around 45 MB instead of 120 MB.
EXCLUDES = [
    "tkinter", "unittest", "pydoc_data", "test",
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtMultimedia",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtOpenGL",
    "matplotlib", "numpy", "pandas", "scipy",
]

VERSION_TEMPLATE = """
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, 0),
    prodvers=({major}, {minor}, {patch}, 0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', '{name}'),
        StringStruct('FileDescription', 'Health reminders and tracking for developers'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', '{internal}'),
        StringStruct('LegalCopyright', 'Local-only health data. No cloud.'),
        StringStruct('OriginalFilename', '{internal}.exe'),
        StringStruct('ProductName', '{name}'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def ensure_icon() -> None:
    if ICON.exists():
        return
    print("Icon missing - generating it...")
    from app.utils.icons import generate_icons

    generate_icons(force=True)


def write_version_file() -> Path:
    parts = (__version__.split(".") + ["0", "0", "0"])[:3]
    major, minor, patch = (int(part) if part.isdigit() else 0 for part in parts)
    path = ROOT / "build" / "version_info.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        VERSION_TEMPLATE.format(
            major=major, minor=minor, patch=patch,
            name=__app_name__, version=__version__, internal=NAME,
        ).strip(),
        encoding="utf-8",
    )
    return path


def build(onefile: bool = True, clean: bool = False) -> int:
    if shutil.which("pyinstaller") is None:
        print("PyInstaller is not installed.\n\n    pip install -r requirements-dev.txt\n")
        return 2

    if clean:
        for folder in ("build", "dist"):
            shutil.rmtree(ROOT / folder, ignore_errors=True)
        print("Removed build/ and dist/")

    ensure_icon()

    command = [
        "pyinstaller",
        "--noconfirm",
        "--clean",
        "--noconsole",
        "--name", NAME,
        "--onefile" if onefile else "--onedir",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]

    if ICON.exists():
        command += ["--icon", str(ICON)]
        separator = ";" if sys.platform == "win32" else ":"
        command += ["--add-data", f"{ROOT / 'resources'}{separator}resources"]

    if sys.platform == "win32":
        command += ["--version-file", str(write_version_file())]
        for module in WINDOWS_HIDDEN_IMPORTS:
            command += ["--hidden-import", module]

    for module in HIDDEN_IMPORTS:
        command += ["--hidden-import", module]
    for module in EXCLUDES:
        command += ["--exclude-module", module]

    command.append(str(ENTRY))

    print("Running:\n  " + " ".join(command) + "\n")
    result = subprocess.run(command, cwd=str(ROOT))
    if result.returncode != 0:
        print("\nBuild failed.")
        return result.returncode

    artefact = ROOT / "dist" / (f"{NAME}.exe" if sys.platform == "win32" else NAME)
    print("\nBuild complete.")
    if artefact.exists():
        print(f"  {artefact}  ({artefact.stat().st_size / 1_048_576:.1f} MB)")
    print("\nNext steps:")
    print("  1. Run the executable once to create the database and tray icon.")
    print("  2. Enable 'Start with Windows' in Settings, or run scripts/install_startup.py")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--onefile", action="store_true", default=True,
                       help="single .exe (default)")
    group.add_argument("--onedir", action="store_true", help="folder build, starts faster")
    parser.add_argument("--clean", action="store_true", help="remove build/ and dist/ first")
    args = parser.parse_args()
    return build(onefile=not args.onedir, clean=args.clean)


if __name__ == "__main__":
    sys.exit(main())
