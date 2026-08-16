"""Configure Developer Health Guardian to run when Windows starts.

    python -m scripts.install_startup --status
    python -m scripts.install_startup                       registry (default)
    python -m scripts.install_startup --method shortcut     Startup folder
    python -m scripts.install_startup --method task --delay 60
    python -m scripts.install_startup --remove

Three mechanisms, because environments differ:

registry
    ``HKCU\\...\\CurrentVersion\\Run``.  No admin rights, survives profile
    roaming, and is what the in-app "Start with Windows" toggle uses.
shortcut
    A ``.lnk`` in the user's Startup folder.  Visible and easy for a user to
    remove by hand, which some IT policies prefer.
task
    A Scheduled Task with a delayed trigger.  The best option on a slow
    machine: it lets Windows finish logging in before the guardian starts.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import __app_name__  # noqa: E402
from app.utils.paths import executable_path, is_frozen, project_root  # noqa: E402
from app.utils.win_integration import (  # noqa: E402
    IS_WINDOWS,
    RUN_VALUE_NAME,
    is_run_at_startup,
    set_run_at_startup,
)

TASK_NAME = "DeveloperHealthGuardian"

TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Starts Developer Health Guardian after logon.</Description>
    <URI>\\{task_name}</URI>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <Delay>PT{delay}S</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>{arguments}</Arguments>
      <WorkingDirectory>{working_dir}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _command_parts() -> tuple:
    """Split the launch command into (executable, arguments)."""
    if is_frozen():
        return sys.executable, "--minimised"
    python = Path(sys.executable)
    # pythonw.exe runs without a console window - much better at logon.
    pythonw = python.with_name("pythonw.exe")
    if pythonw.exists():
        python = pythonw
    return str(python), f'"{project_root() / "main.py"}" --minimised'


# ---------------------------------------------------------------------------
def install_registry() -> bool:
    executable, arguments = _command_parts()
    command = f'"{executable}" {arguments}'.strip()
    if set_run_at_startup(True, command):
        print(f"Registry entry '{RUN_VALUE_NAME}' created:\n  {command}")
        return True
    print("Could not write the registry entry.")
    return False


def remove_registry() -> bool:
    if set_run_at_startup(False):
        print("Registry entry removed.")
        return True
    return False


# ---------------------------------------------------------------------------
def startup_folder() -> Path:
    import os

    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def install_shortcut() -> bool:
    try:
        from win32com.client import Dispatch
    except ImportError:
        print("Creating a shortcut needs pywin32:\n\n    pip install pywin32\n")
        return False

    executable, arguments = _command_parts()
    target = startup_folder() / f"{__app_name__}.lnk"
    target.parent.mkdir(parents=True, exist_ok=True)

    shell = Dispatch("WScript.Shell")
    shortcut = shell.CreateShortCut(str(target))
    shortcut.TargetPath = executable
    shortcut.Arguments = arguments
    shortcut.WorkingDirectory = str(project_root())
    shortcut.Description = "Health reminders and tracking for developers"
    icon = project_root() / "resources" / "icons" / "app.ico"
    if icon.exists():
        shortcut.IconLocation = str(icon)
    shortcut.save()
    print(f"Shortcut created:\n  {target}")
    return True


def remove_shortcut() -> bool:
    target = startup_folder() / f"{__app_name__}.lnk"
    if target.exists():
        target.unlink()
        print(f"Removed {target}")
        return True
    print("No startup shortcut found.")
    return False


# ---------------------------------------------------------------------------
def install_task(delay: int = 30) -> bool:
    executable, arguments = _command_parts()
    xml = TASK_XML.format(
        task_name=TASK_NAME,
        delay=max(0, int(delay)),
        command=executable,
        arguments=arguments.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"),
        working_dir=project_root(),
    )
    # schtasks requires the XML file to be UTF-16.
    with tempfile.NamedTemporaryFile("wb", suffix=".xml", delete=False) as handle:
        handle.write(xml.encode("utf-16"))
        xml_path = handle.name

    try:
        result = subprocess.run(
            ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            print(f"Scheduled task '{TASK_NAME}' created (starts {delay}s after logon).")
            return True
        print(f"schtasks failed:\n{result.stdout}{result.stderr}")
        return False
    finally:
        Path(xml_path).unlink(missing_ok=True)


def remove_task() -> bool:
    result = subprocess.run(
        ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"], capture_output=True, text=True
    )
    if result.returncode == 0:
        print(f"Scheduled task '{TASK_NAME}' removed.")
        return True
    print("No scheduled task found.")
    return False


# ---------------------------------------------------------------------------
def show_status() -> None:
    executable, arguments = _command_parts()
    print(f"{__app_name__} startup status\n")
    print(f"  Launch command : \"{executable}\" {arguments}")
    print(f"  Frozen build   : {'yes' if is_frozen() else 'no (running from source)'}")
    print(f"  Registry entry : {'present' if is_run_at_startup() else 'absent'}")

    shortcut = startup_folder() / f"{__app_name__}.lnk"
    print(f"  Startup folder : {'present' if shortcut.exists() else 'absent'}")

    if IS_WINDOWS:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME], capture_output=True, text=True
        )
        print(f"  Scheduled task : {'present' if result.returncode == 0 else 'absent'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--method", choices=("registry", "shortcut", "task"),
                        default="registry")
    parser.add_argument("--delay", type=int, default=30,
                        help="seconds to wait after logon (task method only)")
    parser.add_argument("--remove", action="store_true", help="undo the chosen method")
    parser.add_argument("--status", action="store_true", help="report current configuration")
    args = parser.parse_args()

    if not IS_WINDOWS:
        print(f"This script configures Windows startup; the current platform is "
              f"{sys.platform}.\nNothing to do.")
        return 0

    if args.status:
        show_status()
        return 0

    actions = {
        ("registry", False): install_registry,
        ("registry", True): remove_registry,
        ("shortcut", False): install_shortcut,
        ("shortcut", True): remove_shortcut,
        ("task", False): lambda: install_task(args.delay),
        ("task", True): remove_task,
    }
    return 0 if actions[(args.method, args.remove)]() else 1


if __name__ == "__main__":
    sys.exit(main())
