import sys
import uuid

import pytest

from lan_mic_suppressor import shell_integration as shell

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Start menu and Run key are Windows only")


@pytest.fixture
def run_key():
    """A throwaway key under HKCU instead of the real Run key."""
    import winreg

    key = rf"Software\LanMicSuppressorTest\{uuid.uuid4().hex}"
    yield key
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        pass


def test_autostart_entry_round_trip(run_key, tmp_path):
    exe = tmp_path / "Lan Mic.exe"
    assert shell.read_autostart(run_key) is None
    shell.set_autostart(exe, run_key)
    assert shell.read_autostart(run_key) == f'"{exe}" --background'
    shell.set_autostart(None, run_key)
    assert shell.read_autostart(run_key) is None
    shell.set_autostart(None, run_key)  # removing twice is fine


def test_sync_creates_moves_and_removes(run_key, tmp_path):
    lnk = tmp_path / "menu" / shell.SHORTCUT_NAME
    exe = tmp_path / "app's folder" / "LanMicSuppressor.exe"  # a quote in the path must not break the script
    exe.parent.mkdir()
    exe.write_bytes(b"")

    result = shell.sync(exe, start_menu=True, start_with_windows=True, shortcut_exe="", lnk=lnk, run_key=run_key)
    assert result.error is None
    assert lnk.exists() and result.shortcut_exe == str(exe)
    assert shell.read_autostart(run_key) == shell.autostart_command(exe)

    moved = tmp_path / "elsewhere" / "LanMicSuppressor.exe"
    result = shell.sync(moved, True, True, result.shortcut_exe, lnk=lnk, run_key=run_key)
    assert result.shortcut_exe == str(moved)
    assert shell.read_autostart(run_key) == shell.autostart_command(moved)

    result = shell.sync(moved, False, False, result.shortcut_exe, lnk=lnk, run_key=run_key)
    assert result.error is None and result.shortcut_exe == ""
    assert not lnk.exists()
    assert shell.read_autostart(run_key) is None
