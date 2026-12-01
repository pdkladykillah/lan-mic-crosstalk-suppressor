"""Windows integration of the .exe: a Start menu shortcut, which is what
Windows Search finds, and an entry that starts the app with Windows.

Both belong to the current user only (no admin rights): the shortcut lives
in %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs and the startup entry
is a value under HKCU\\...\\CurrentVersion\\Run. They point at the .exe where
it is now; `sync` rewrites them when the file has moved, and removes them
when the option is off.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "LAN Mic Crosstalk Suppressor"
SHORTCUT_NAME = f"{APP_NAME}.lnk"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "LanMicCrosstalkSuppressor"
BACKGROUND_FLAG = "--background"

# WScript.Shell writes .lnk files without extra packages. Paths arrive as
# environment variables so no quoting can break the script.
_SHORTCUT_SCRIPT = (
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LMCS_LNK);"
    "$s.TargetPath = $env:LMCS_EXE;"
    "$s.WorkingDirectory = $env:LMCS_DIR;"
    "$s.Description = $env:LMCS_DESC;"
    "$s.IconLocation = $env:LMCS_EXE + ',0';"
    "$s.Save()"
)


class ShellError(Exception):
    pass


def start_menu_dir() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def autostart_command(exe: Path) -> str:
    return f'"{exe}" {BACKGROUND_FLAG}'


# ---------------------------------------------------------------- startup


def read_autostart(key: str = RUN_KEY) -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            value, _type = winreg.QueryValueEx(handle, RUN_VALUE)
            return value if isinstance(value, str) else None
    except OSError:
        return None


def set_autostart(exe: Path | None, key: str = RUN_KEY) -> None:
    """Start `exe --background` at sign-in, or remove the entry when `exe` is None."""
    import winreg

    try:
        if exe is None:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
                    winreg.DeleteValue(handle, RUN_VALUE)
            except FileNotFoundError:
                pass
            return
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.SetValueEx(handle, RUN_VALUE, 0, winreg.REG_SZ, autostart_command(exe))
    except OSError as exc:
        raise ShellError(str(exc)) from exc


# ---------------------------------------------------------------- shortcut


def write_shortcut(lnk: Path, exe: Path, timeout: float = 30.0) -> None:
    lnk.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(LMCS_LNK=str(lnk), LMCS_EXE=str(exe), LMCS_DIR=str(exe.parent),
               LMCS_DESC="Mute microphone bleed from the PC next to you")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SHORTCUT_SCRIPT],
            env=env, capture_output=True, text=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ShellError(str(exc)) from exc
    if result.returncode != 0 or not lnk.exists():
        raise ShellError((result.stderr or "shortcut was not created").strip().splitlines()[-1])


def remove_shortcut(lnk: Path) -> None:
    try:
        lnk.unlink(missing_ok=True)
    except OSError as exc:
        raise ShellError(str(exc)) from exc


# ---------------------------------------------------------------- both


@dataclass
class SyncResult:
    shortcut_exe: str  # the .exe the shortcut points to now, "" when there is none
    error: str | None = None


def sync(exe: Path, start_menu: bool, start_with_windows: bool, shortcut_exe: str,
         lnk: Path | None = None, run_key: str = RUN_KEY) -> SyncResult:
    """Make the shortcut and the startup entry match the two options.

    `shortcut_exe` is what the shortcut was last written for: the shortcut is
    only rewritten (a PowerShell call) when it is missing or the .exe moved.
    Runs on a background thread. Errors are returned, not raised.
    """
    if sys.platform != "win32":
        return SyncResult(shortcut_exe)
    lnk = lnk or start_menu_dir() / SHORTCUT_NAME
    errors = []
    try:
        if start_menu:
            if not lnk.exists() or shortcut_exe != str(exe):
                write_shortcut(lnk, exe)
            shortcut_exe = str(exe)
        else:
            remove_shortcut(lnk)
            shortcut_exe = ""
    except ShellError as exc:
        errors.append(str(exc))
    try:
        wanted = autostart_command(exe) if start_with_windows else None
        if read_autostart(run_key) != wanted:
            set_autostart(exe if start_with_windows else None, run_key)
    except ShellError as exc:
        errors.append(str(exc))
    return SyncResult(shortcut_exe, "; ".join(errors) or None)
