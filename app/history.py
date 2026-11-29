"""Every dictation, kept locally in SQLite, plus the stats shown on the home screen."""

import sqlite3
import threading
import time

from . import config

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None

TYPING_WPM = 40  # average typing speed, for the "time saved" number


def _db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        config.SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(str(config.HISTORY_FILE), check_same_thread=False)
        _conn.execute(
            """CREATE TABLE IF NOT EXISTS dictations (
                id INTEGER PRIMARY KEY,
                ts REAL NOT NULL,
                app TEXT,
                raw TEXT,
                text TEXT,
                words INTEGER,
                audio_s REAL,
                total_ms INTEGER,
                how TEXT
            )"""
        )
        _conn.commit()
    return _conn


def add(app: str, raw: str, text: str, audio_s: float, total_ms: int, how: str) -> int:
    with _lock:
        cur = _db().execute(
            "INSERT INTO dictations (ts, app, raw, text, words, audio_s, total_ms, how) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (time.time(), app, raw, text, len(text.split()), audio_s, total_ms, how),
        )
        _db().commit()
        return cur.lastrowid


def recent(limit: int = 60) -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT id, ts, app, text, words, total_ms, how FROM dictations "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {"id": r[0], "ts": r[1], "app": r[2], "text": r[3], "words": r[4],
         "ms": r[5], "how": r[6]}
        for r in rows
    ]


def last_text() -> str:
    with _lock:
        row = _db().execute("SELECT text FROM dictations ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row else ""


def delete(item_id: int) -> None:
    with _lock:
        _db().execute("DELETE FROM dictations WHERE id = ?", (item_id,))
        _db().commit()


def clear() -> None:
    with _lock:
        _db().execute("DELETE FROM dictations")
        _db().commit()


def stats() -> dict:
    midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    with _lock:
        total_words, total_audio = _db().execute(
            "SELECT COALESCE(SUM(words), 0), COALESCE(SUM(audio_s), 0) FROM dictations"
        ).fetchone()
        today = _db().execute(
            "SELECT COALESCE(SUM(words), 0) FROM dictations WHERE ts >= ?", (midnight,)
        ).fetchone()[0]
    wpm = round(total_words / (total_audio / 60)) if total_audio > 5 else 0
    saved_min = max(0.0, total_words / TYPING_WPM - total_audio / 60)
    return {
        "today": int(today),
        "total": int(total_words),
        "wpm": int(wpm),
        "saved_min": round(saved_min),
    }
