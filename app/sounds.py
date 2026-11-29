"""Soft start / stop / cancel chimes, with a cooldown so mashing the key stays quiet."""

import sys
import threading
import time
from pathlib import Path

from . import config

COOLDOWN = 0.25
_last = 0.0
_lock = threading.Lock()


def _path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "sounds" / f"{name}.wav"


def play(name: str) -> None:
    global _last
    if not config.SOUNDS:
        return
    now = time.monotonic()
    with _lock:
        if now - _last < COOLDOWN:
            return
        _last = now
    try:
        import winsound

        path = _path(name)
        if path.exists():
            winsound.PlaySound(
                str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            )
    except Exception:
        pass
