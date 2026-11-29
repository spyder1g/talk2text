"""PyInstaller entry point for Talk2Text.exe."""

import ctypes
import sys
from pathlib import Path


def unblock_app_files() -> None:
    """Remove Mark-of-the-Web from our own files.

    Windows tags every file extracted from a downloaded zip with a
    Zone.Identifier stream, and .NET refuses to load tagged DLLs — which
    kills the UI engine (pythonnet) on any machine the zip was sent to.
    Deleting the tag is just deleting the alternate data stream.
    """
    if not getattr(sys, "frozen", False):
        return
    app_dir = Path(sys.executable).parent
    for path in app_dir.rglob("*"):
        if path.is_file():
            try:
                (path.parent / (path.name + ":Zone.Identifier")).unlink()
            except OSError:
                pass


def main() -> None:
    unblock_app_files()
    try:
        from app.webgui import main as run

        run()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(
            None,
            "Talk2Text could not start.\n\n"
            "Most common fix: delete this folder, right-click the downloaded "
            "Talk2Text.zip, choose Properties, tick 'Unblock', click OK, "
            "then extract it again and run Talk2Text.exe.\n\n"
            f"Details: {type(exc).__name__}: {exc}",
            "Talk2Text",
            0x10,  # MB_ICONERROR
        )
        raise


if __name__ == "__main__":
    main()
