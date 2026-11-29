"""Put text at the cursor of the focused app (clipboard + Ctrl+V), and read the selection.

The user's clipboard is saved first and put back afterwards.
"""

import time

import keyboard
import pyperclip


def _safe_paste() -> str | None:
    try:
        return pyperclip.paste()
    except Exception:
        return None


def inject_text(text: str) -> None:
    if not text:
        return
    saved = _safe_paste()
    pyperclip.copy(text)
    time.sleep(0.04)
    keyboard.send("ctrl+v")
    if saved is not None:
        time.sleep(0.35)  # let the target app read the clipboard first
        try:
            pyperclip.copy(saved)
        except Exception:
            pass


def read_selection() -> str:
    """Copy whatever is selected in the focused app, without losing the clipboard."""
    saved = _safe_paste()
    sentinel = f"__t2t_{time.time_ns()}__"
    try:
        pyperclip.copy(sentinel)
    except Exception:
        return ""
    keyboard.send("ctrl+c")
    selection = ""
    for _ in range(12):
        time.sleep(0.03)
        current = _safe_paste()
        if current and current != sentinel:
            selection = current
            break
    if saved is not None:
        try:
            pyperclip.copy(saved)
        except Exception:
            pass
    return selection
