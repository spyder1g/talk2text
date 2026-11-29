"""Which app is the user dictating into? Drives the writing style.

Reads the foreground window's process name and title with plain Win32 calls.
"""

import ctypes
import ctypes.wintypes as wt
import os

_user32 = ctypes.WinDLL("user32")  # private handles, see overlay.py
_kernel32 = ctypes.WinDLL("kernel32")

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_user32.GetForegroundWindow.restype = wt.HWND
_user32.GetWindowTextLengthW.argtypes = [wt.HWND]
_user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_kernel32.OpenProcess.restype = wt.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
]
_kernel32.CloseHandle.argtypes = [wt.HANDLE]

MESSAGE_APPS = {
    "slack", "discord", "teams", "ms-teams", "whatsapp", "telegram", "signal",
    "messenger", "skype", "zoom", "element", "beeper",
}
EMAIL_APPS = {"outlook", "olk", "thunderbird", "hxoutlook", "mailspring", "em client"}
MESSAGE_TITLES = (
    "slack", "discord", "whatsapp", "messenger", "telegram", "instagram",
    "messages", "teams", "x.com", "twitter", "linkedin messaging",
)
EMAIL_TITLES = ("gmail", "inbox", "outlook", "mail", "proton mail", "superhuman")
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "arc", "vivaldi"}


def foreground() -> tuple[str, str]:
    """(process name without .exe, window title) of the focused window."""
    hwnd = _user32.GetForegroundWindow()
    length = _user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value

    pid = wt.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name = ""
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if handle:
        size = wt.DWORD(1024)
        path = ctypes.create_unicode_buffer(1024)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            name = os.path.splitext(os.path.basename(path.value))[0].lower()
        _kernel32.CloseHandle(handle)
    return name, title


def classify(name: str, title: str) -> str:
    """messages / email / other"""
    t = title.lower()
    if name in MESSAGE_APPS:
        return "messages"
    if name in EMAIL_APPS:
        return "email"
    if name in BROWSERS:
        if any(k in t for k in EMAIL_TITLES):
            return "email"
        if any(k in t for k in MESSAGE_TITLES):
            return "messages"
    return "other"


def pretty_name(name: str, title: str) -> str:
    """Short label for the history list."""
    if name in BROWSERS and title:
        # "Inbox (3) - you@x.com - Gmail - Google Chrome" -> "Gmail"
        parts = [p.strip() for p in title.replace("—", "-").split(" - ") if p.strip()]
        if len(parts) >= 2:
            return parts[-2][:40]
    return {
        "msedge": "Edge", "chrome": "Chrome", "windowsterminal": "Terminal",
        "code": "VS Code", "claude": "Claude", "notepad": "Notepad",
        "winword": "Word", "excel": "Excel", "olk": "Outlook",
    }.get(name, name.capitalize() if name else "Unknown")
