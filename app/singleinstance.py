"""One copy at a time: two instances would double-record and double-paste."""

import ctypes

_MUTEX_NAME = "Global\\Talk2TextSingleInstance"
_OLD_MUTEX = "Global\\AquaLocalSingleInstance"   # the app's name before Talk2Text
_handle = None  # keep the mutex alive for the whole process

ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000
_FLAGS = 0x40 | 0x40000 | 0x10000   # info icon, topmost, foreground


def already_running() -> bool:
    global _handle
    kernel32 = ctypes.windll.kernel32
    _handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    return kernel32.GetLastError() == ERROR_ALREADY_EXISTS


def old_version_running() -> bool:
    kernel32 = ctypes.WinDLL("kernel32")
    h = kernel32.OpenMutexW(SYNCHRONIZE, False, _OLD_MUTEX)
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def show_already_running_message() -> None:
    ctypes.windll.user32.MessageBoxW(
        None,
        "Talk2Text is already running. Click the small bar at the bottom of the "
        "screen, or its icon in the system tray (bottom-right of the taskbar).",
        "Talk2Text",
        _FLAGS,
    )


def show_old_version_message() -> None:
    ctypes.windll.user32.MessageBoxW(
        None,
        "Aqua Local (the old version of this app) is still running, and both would "
        "grab the same key. Quit Aqua Local from its tray icon, then open Talk2Text again.",
        "Talk2Text",
        _FLAGS,
    )
