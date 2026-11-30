"""One window of the app per Windows session.

A second copy would capture the same microphone and play into the same
VB-CABLE, and Windows mixes the two streams, so the gate of one copy no
longer decides what Discord hears. The first copy holds a named mutex. A
later copy finds it, signals a named event that the first copy waits on
("show your window"), and exits.

Windows frees the mutex when its process dies, so a crash never leaves the
app locked out. Elsewhere than Windows every method is a no-op and the app
behaves as before.
"""

from __future__ import annotations

import sys
import threading
from typing import Callable

DEFAULT_NAME = "LanMicCrosstalkSuppressor"

_ERROR_ALREADY_EXISTS = 183
_EVENT_MODIFY_STATE = 0x0002
_INFINITE = 0xFFFFFFFF
_WAIT_OBJECT_0 = 0
_ASFW_ANY = 0xFFFFFFFF

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    _k32.CreateMutexW.restype = wintypes.HANDLE
    _k32.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    _k32.CreateEventW.restype = wintypes.HANDLE
    _k32.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    _k32.OpenEventW.restype = wintypes.HANDLE
    _k32.SetEvent.argtypes = (wintypes.HANDLE,)
    _k32.SetEvent.restype = wintypes.BOOL
    _k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    _k32.WaitForSingleObject.restype = wintypes.DWORD
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.CloseHandle.restype = wintypes.BOOL
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _u32.AllowSetForegroundWindow.argtypes = (wintypes.DWORD,)
    _u32.AllowSetForegroundWindow.restype = wintypes.BOOL


class SingleInstance:
    def __init__(self, name: str = DEFAULT_NAME) -> None:
        # "Local\" scopes the names to this user's logon session.
        self._mutex_name = f"Local\\{name}.Instance"
        self._event_name = f"Local\\{name}.Show"
        self._mutex = None
        self._event = None
        self._thread: threading.Thread | None = None
        self._closing = False

    def acquire(self) -> bool:
        """True if this is the first copy (and now holds the lock)."""
        if sys.platform != "win32":
            return True
        handle = _k32.CreateMutexW(None, False, self._mutex_name)
        error = ctypes.get_last_error()
        if not handle:
            return True  # cannot tell; better two copies than none
        if error == _ERROR_ALREADY_EXISTS:
            _k32.CloseHandle(handle)
            return False
        self._mutex = handle
        # Auto-reset: one SetEvent wakes the listener once.
        self._event = _k32.CreateEventW(None, False, False, self._event_name)
        return True

    def listen(self, on_show: Callable[[], None]) -> None:
        """Call `on_show` (on a background thread) each time a later copy starts."""
        if self._event is None or self._thread is not None:
            return

        def wait() -> None:
            while True:
                result = _k32.WaitForSingleObject(self._event, _INFINITE)
                if self._closing or result != _WAIT_OBJECT_0:
                    return
                on_show()

        self._thread = threading.Thread(target=wait, name="single-instance", daemon=True)
        self._thread.start()

    def signal_existing(self) -> bool:
        """Ask the first copy to show its window. True if the signal was sent."""
        if sys.platform != "win32":
            return False
        handle = _k32.OpenEventW(_EVENT_MODIFY_STATE, False, self._event_name)
        if not handle:
            return False
        try:
            # This process was started by the user, so it may hand the right
            # to take the foreground to the first copy.
            _u32.AllowSetForegroundWindow(_ASFW_ANY)
            return bool(_k32.SetEvent(handle))
        finally:
            _k32.CloseHandle(handle)

    def release(self) -> None:
        """Give up the lock, so that a copy started next (after an update) runs."""
        if self._mutex is None:
            return
        self._closing = True
        if self._thread is not None:
            _k32.SetEvent(self._event)  # wakes the listener, which sees _closing
            self._thread.join(timeout=1.0)
            self._thread = None
        _k32.CloseHandle(self._event)
        _k32.CloseHandle(self._mutex)
        self._event = None
        self._mutex = None
