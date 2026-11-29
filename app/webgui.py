"""Main window (pywebview / Edge WebView2 rendering assets/ui/index.html) + tray icon.

The page is pure presentation; this module bridges it to the Controller.
Closing the window hides it to the tray; the tray menu reopens or quits.

NOTE: pywebview builds a JS proxy from every PUBLIC attribute of the js_api
object, recursing into them. Anything that isn't an API method must be
underscore-private, or it walks huge native object graphs and stalls startup.
"""

import json
import sys
import threading
from pathlib import Path

import keyboard
import pyperclip
import pystray
import webview
from PIL import Image

from . import cleanup, config, downloads, history
from .controller import Controller
from .overlay import Overlay
from .recorder import list_microphones

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Talk2Text"


def asset(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / name


def _set_launch_at_login(on: bool) -> None:
    import winreg

    if getattr(sys, "frozen", False):
        cmd = f'"{sys.executable}" --hidden'
    else:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        script = Path(__file__).resolve().parent.parent / "run_gui.py"
        cmd = f'"{pyw}" "{script}" --hidden'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


def _fix_startup_entry() -> None:
    """Drop the old Aqua Local startup entry (carrying its on/off over) and keep ours
    pointing at wherever this copy lives, in case the folder was moved."""
    import winreg

    if not getattr(sys, "frozen", False):
        return  # source/test runs never touch the real startup entry
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
            try:
                winreg.QueryValueEx(key, "AquaLocal")
                winreg.DeleteValue(key, "AquaLocal")
                if not config.LAUNCH_AT_LOGIN:
                    config.LAUNCH_AT_LOGIN = True
                    config.save()
            except FileNotFoundError:
                pass
        if config.LAUNCH_AT_LOGIN:
            _set_launch_at_login(True)
    except OSError as exc:
        config.log(f"startup entry check failed: {exc}")


def _start_menu_shortcut() -> None:
    """Start menu entry so people can find the app again after unzipping it anywhere."""
    import os
    import subprocess

    if not getattr(sys, "frozen", False):
        return
    programs = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    if not programs.is_dir():
        return
    lnk = programs / "Talk2Text.lnk"
    exe = sys.executable.replace("'", "''")
    script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{str(lnk).replace(chr(39), chr(39) * 2)}');"
              f"$s.TargetPath='{exe}';$s.WorkingDirectory='{str(Path(sys.executable).parent).replace(chr(39), chr(39) * 2)}';"
              f"$s.Description='Talk2Text voice dictation';$s.Save()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       creationflags=0x08000000, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        config.log(f"start menu shortcut failed: {exc}")


class Api:
    def __init__(self):
        self._window = None
        self._tray = None
        self._status = ("loading", "")
        self._page_ready = False
        self._hidden = True
        self._greeted = False
        self._shown_at = 0.0
        self._overlay = Overlay(anchor=config.OVERLAY_POS, on_click=self._pill_clicked,
                                on_moved=self._pill_moved)
        self._overlay.enabled = config.SHOW_OVERLAY
        self._controller = Controller(self._on_status, self._overlay)
        self._overlay.level_fn = self._controller.recorder.level
        self._gpu = downloads.nvidia_gpu()
        self._speed_job = downloads.Job("fast engine")
        self._ai_job = downloads.Job("AI cleanup")

    # -- status (engine thread -> page) ---------------------------------------
    # evaluate_js can block while the window is hidden (WebView2 suspends), which
    # would wedge the keyboard hook thread. So push from a throwaway thread, and
    # not at all while hidden; the page re-reads state when shown.

    def _on_status(self, code: str, detail: str = "") -> None:
        self._status = (code, detail)
        if code == "ready" and not self._greeted:
            self._greeted = True
            self._overlay.flash("Talk2Text is ready", 2.2)
        if self._window and self._page_ready and not self._hidden:
            threading.Thread(target=self._push, daemon=True).start()

    def _push(self) -> None:
        try:
            self._window.evaluate_js(f"onStatus({json.dumps(self.get_state())})")
        except Exception:
            pass

    # -- read ------------------------------------------------------------------

    def get_state(self) -> dict:
        self._page_ready = True
        code, detail = self._status
        t = self._controller.transcriber
        return {
            "status": code,
            "detail": detail,
            "engine": t.describe() if t.ready else "",
            "gpu": t.device == "cuda",
            "cleanup": cleanup.status(),
            "stats": history.stats(),
            "history": history.recent(),
            "setup": self._setup_state(),
        }

    def _setup_state(self) -> dict:
        gpu = self._gpu
        speed_ok = downloads.speed_pack_installed()
        return {
            "gpu": gpu["name"] if gpu else "",
            # turbo needs ~2 GB of video memory; smaller cards stay on the processor
            "speed_offer": bool(gpu and gpu["vram_gb"] >= 3.5 and not speed_ok),
            "speed_gb": downloads.speed_pack_gb(),
            "speed": self._speed_job.snapshot(),
            "ai_installed": bool(downloads.ollama_exe()),
            "ai_gb": round(downloads.ai_download_gb(), 1),
            "ai": self._ai_job.snapshot(),
        }

    # -- one-click setup -------------------------------------------------------

    def start_speed_pack(self) -> dict:
        def done():
            config.log("fast engine installed, reloading the speech model")
            self._controller.reload_model()

        self._speed_job.start(downloads.install_speed_pack, on_done=done)
        return self.get_state()

    def start_ai_setup(self) -> dict:
        def done():
            config.AI_CLEANUP = True
            config.save()
            self._recheck_cleanup()

        self._ai_job.start(downloads.install_ai, on_done=done)
        return self.get_state()

    def get_settings(self) -> dict:
        s = {k: getattr(config, k) for k in config.USER_KEYS}
        s["_mics"] = list_microphones()
        return s

    # -- write -----------------------------------------------------------------

    def set_setting(self, key: str, value) -> dict:
        if key not in config.USER_KEYS:
            return {"ok": False, "detail": "Unknown setting"}
        default = config.DEFAULTS[key]
        try:
            if isinstance(default, bool):
                value = bool(value)
            elif isinstance(default, (int, float)):
                value = type(default)(value)
            elif isinstance(default, list):
                value = [v for v in value if (str(v).strip() if not isinstance(v, list) else str(v[0]).strip())]
            else:
                value = str(value).strip()
        except (TypeError, ValueError):
            return {"ok": False, "detail": "That value doesn't work here"}
        old = getattr(config, key)
        setattr(config, key, value)
        config.save()

        if key in ("HOTKEY", "CANCEL_KEY", "SUPPRESS_HOTKEY"):
            self._controller.rebind()
        elif key in ("ENGINE", "GPU_MODEL", "CPU_MODEL") and old != value:
            self._controller.reload_model()
        elif key in ("AI_CLEANUP", "OLLAMA_MODEL", "OLLAMA_URL"):
            threading.Thread(target=self._recheck_cleanup, daemon=True).start()
        elif key == "SHOW_OVERLAY":
            self._overlay.enabled = value
        elif key == "LAUNCH_AT_LOGIN":
            try:
                _set_launch_at_login(value)
            except OSError as exc:
                return {"ok": False, "detail": f"Couldn't change startup: {exc}"}
        return {"ok": True}

    def _recheck_cleanup(self) -> None:
        cleanup.check()
        if config.AI_CLEANUP:
            cleanup.warm()
        self._on_status(*self._status)

    def capture_key(self) -> str:
        """Grab the next key press for rebinding (our hooks paused meanwhile)."""
        self._controller.stop()
        try:
            return keyboard.read_key(suppress=False)
        except Exception:
            return ""
        finally:
            self._controller.rebind()

    def copy_text(self, text: str) -> None:
        pyperclip.copy(text)

    def delete_item(self, item_id: int) -> dict:
        history.delete(int(item_id))
        return self.get_state()

    def clear_history(self) -> dict:
        history.clear()
        return self.get_state()

    def open_log(self) -> None:
        import os

        if config.LOG_FILE.exists():
            os.startfile(str(config.LOG_FILE))

    # -- window / pill / tray --------------------------------------------------

    def hide(self) -> None:
        self._hidden = True
        if self._window:
            self._window.hide()

    def hide_on_blur(self) -> None:
        """Click-away close. Ignores the stray blur WebView2 fires as the menu appears."""
        import time

        if time.monotonic() - self._shown_at > 0.8:
            self.hide()

    def _activate(self) -> None:
        import ctypes

        from System import Action

        form = self._window.native
        hwnd = form.Handle.ToInt64()

        def go():
            form.Activate()
            ctypes.WinDLL("user32").SetForegroundWindow(ctypes.c_void_p(hwnd))

        form.Invoke(Action(go))

    def minimize(self) -> None:
        self.hide()

    def start_drag(self) -> None:
        """Native Windows title-bar drag, started from the page's header."""
        import ctypes

        from System import Action  # pythonnet, ships with pywebview on Windows

        form = self._window.native
        hwnd = form.Handle.ToInt64()

        def go():
            u32 = ctypes.WinDLL("user32")
            u32.ReleaseCapture()
            u32.SendMessageW(ctypes.c_void_p(hwnd), 0x00A1, 2, 0)  # WM_NCLBUTTONDOWN, HTCAPTION

        form.Invoke(Action(go))

    def _pill_clicked(self) -> None:
        if self._controller.finish_hands_free():
            return
        if self._controller.state != "idle":
            return
        if self._hidden:
            self._show()
        else:
            self.hide()

    def _pill_moved(self, anchor) -> None:
        config.OVERLAY_POS = [int(anchor[0]), int(anchor[1])]
        config.save()

    def _place_menu(self) -> None:
        """Put the menu just above the pill, inside that monitor's work area.

        Uses SetWindowPos directly in physical pixels: pywebview's move() passes
        None for the size, which ctypes rejects once anything has set argtypes.
        """
        import ctypes

        from .overlay import MONITORINFO, user32 as u32, wt

        hwnd = self._window.native.Handle.ToInt64()
        rect = wt.RECT()
        u32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        scale = self._overlay._scale or 1.0
        cx, bottom = self._overlay.anchor
        x, y = cx - w // 2, bottom - int(44 * scale) - h
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        mon = u32.MonitorFromPoint(wt.POINT(cx, bottom - 10), 2)
        if mon and u32.GetMonitorInfoW(mon, ctypes.byref(info)):
            r, m = info.rcWork, int(8 * scale)
            x = min(max(x, r.left + m), r.right - m - w)
            y = min(max(y, r.top + m), r.bottom - m - h)
        u32.SetWindowPos(ctypes.c_void_p(hwnd), None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)

    def _show(self, icon=None, item=None) -> None:
        self._hidden = False
        if self._window:
            try:
                self._place_menu()
            except Exception as exc:
                config.log(f"menu position failed: {exc}")
            import time

            self._shown_at = time.monotonic()
            self._window.show()
            try:  # again: WinForms re-centres a form the first time it is shown
                self._place_menu()
                self._activate()
            except Exception as exc:
                config.log(f"menu focus failed: {exc}")
            self._on_status(*self._status)

    def _copy_last(self, icon=None, item=None) -> None:
        text = history.last_text()
        if text:
            pyperclip.copy(text)

    def _quit(self, icon=None, item=None) -> None:
        self._controller.stop()
        if self._tray:
            self._tray.stop()
        if self._window:
            self._window.destroy()

    def _start_tray(self) -> None:
        image = Image.open(asset("icon.png")).resize((64, 64))
        menu = pystray.Menu(
            pystray.MenuItem("Open Talk2Text", self._show, default=True),
            pystray.MenuItem("Copy last dictation", self._copy_last),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._quit),
        )
        self._tray = pystray.Icon("Talk2Text", image, "Talk2Text", menu)
        threading.Thread(target=self._tray.run, daemon=True).start()


def main() -> None:
    from .singleinstance import (already_running, old_version_running,
                                 show_already_running_message, show_old_version_message)

    if already_running():
        show_already_running_message()
        return
    if old_version_running():
        show_old_version_message()
        return

    try:  # crisp overlay + window on scaled displays
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

    # the menu never opens on its own: the pill (or the tray icon) opens it
    api = Api()
    api._window = webview.create_window(
        "Talk2Text",
        url=str(asset("ui/index.html")),
        js_api=api,
        width=820,
        height=580,
        min_size=(700, 480),
        frameless=True,
        easy_drag=False,
        hidden=True,
        on_top=True,
        background_color="#111113" if config.DARK_MODE else "#fafafa",
    )
    api._start_tray()
    api._controller.start()
    threading.Thread(target=_fix_startup_entry, daemon=True).start()
    threading.Thread(target=_start_menu_shortcut, daemon=True).start()

    def first_run():
        # a brand new install opens the menu once, so the setup cards are seen
        if config.FIRST_RUN:
            config.save()
            api._window.events.loaded.wait(20)
            api._show()

    webview.start(first_run)
    api._controller.stop()


if __name__ == "__main__":
    main()
