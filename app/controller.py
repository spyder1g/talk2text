"""The dictation engine: hotkeys, recording, transcription, cleanup, paste.

Flow (same shape as Wispr Flow):
  hold the talk key -> record -> release -> transcribe the whole clip ->
  AI cleanup styled for the app you're in -> paste at the cursor.

Key behaviour:
  hold            push-to-talk, release to finish
  quick tap       hands-free: keeps listening until you tap again
  Ctrl + talk key edit mode: speak an instruction for the selected text
  Esc             cancel, nothing is typed
"""

import threading
import time

import keyboard

from . import cleanup, config, context, history, sounds
from .injector import inject_text, read_selection
from .recorder import Recorder
from .transcriber import Transcriber

IDLE, HOLDING, LOCKED = "idle", "holding", "locked"


class Controller:
    def __init__(self, on_status=None, overlay=None):
        self.on_status = on_status or (lambda code, detail="": None)
        self.overlay = overlay
        self.transcriber = Transcriber()
        self.recorder = Recorder()
        self.state = IDLE
        self._pressed_at = 0.0
        self._key_down = False
        self._edit_mode = False
        self._target = ("", "")       # foreground app when recording started
        self._hooks: list = []
        self._busy = threading.Lock()
        self.last_error = ""

    # -- lifecycle -------------------------------------------------------------

    def start(self) -> None:
        threading.Thread(target=self._load, daemon=True).start()
        self._register()

    def stop(self) -> None:
        self._unregister()
        if self.recorder.recording:
            self.recorder.stop()

    def _load(self) -> None:
        self.on_status("loading", "")
        if config.AI_CLEANUP:
            from .downloads import start_ollama

            start_ollama(wait=15)  # installed but not running yet (e.g. right after boot)
        cleanup.check()
        if config.AI_CLEANUP and cleanup.status()["state"] == "ready":
            cleanup.warm()
        try:
            self.transcriber.load()
        except Exception as exc:
            self.last_error = str(exc)
            config.log(f"model load failed: {exc}")
            self.on_status("error", "Speech model failed to load")
            return
        config.log(f"loaded {self.transcriber.describe()} in {self.transcriber.load_seconds:.1f}s")
        self.on_status("ready", "")

    def reload_model(self) -> None:
        self.transcriber = Transcriber()
        threading.Thread(target=self._load, daemon=True).start()

    # -- hotkeys ---------------------------------------------------------------

    def rebind(self) -> None:
        self._unregister()
        self._register()

    def _register(self) -> None:
        try:
            self._hooks = [
                keyboard.on_press_key(config.HOTKEY, self._on_press, suppress=config.SUPPRESS_HOTKEY),
                keyboard.on_release_key(config.HOTKEY, self._on_release, suppress=config.SUPPRESS_HOTKEY),
                keyboard.on_press_key(config.CANCEL_KEY, self._on_cancel),
            ]
        except (ValueError, KeyError) as exc:
            config.log(f"bad hotkey {config.HOTKEY!r}: {exc}")
            self.on_status("error", f"Can't use '{config.HOTKEY}' as the talk key")

    def _unregister(self) -> None:
        for hook in self._hooks:
            try:
                keyboard.unhook(hook)
            except (KeyError, ValueError):
                pass
        self._hooks = []

    def _on_press(self, event) -> None:
        if self._key_down:  # auto-repeat while held
            return
        self._key_down = True
        if self.state == LOCKED:
            self._finish()          # second tap ends hands-free
            return
        if self.state != IDLE or not self.transcriber.ready:
            return
        self._edit_mode = keyboard.is_pressed("ctrl")
        self._target = context.foreground()
        try:
            self.recorder.start()
        except Exception as exc:
            config.log(f"mic failed: {exc}")
            self._flash("Microphone not available")
            return
        self.state = HOLDING
        self._pressed_at = time.monotonic()
        sounds.play("start")
        cleanup.warm()  # load the cleanup model while the user talks
        if self.overlay:
            self.overlay.show("listening", "Edit" if self._edit_mode else "")
        self.on_status("recording", "")

    def _on_release(self, event) -> None:
        self._key_down = False
        if self.state != HOLDING:
            return
        if time.monotonic() - self._pressed_at < config.TAP_SECONDS:
            self.state = LOCKED     # quick tap: hands-free until tapped again
            if self.overlay:
                self.overlay.show("locked", "Edit" if self._edit_mode else "")
            self.on_status("recording", "hands-free")
            return
        self._finish()

    def finish_hands_free(self) -> bool:
        """Clicking the pill while hands-free finishes, same as a second tap."""
        if self.state == LOCKED:
            self._finish()
            return True
        return False

    def _on_cancel(self, event) -> None:
        if self.state == IDLE:
            return
        self.state = IDLE
        self.recorder.stop()
        sounds.play("cancel")
        if self.overlay:
            self.overlay.flash("Cancelled", 0.9)
        self.on_status("ready", "cancelled")

    # -- processing ------------------------------------------------------------

    def _finish(self) -> None:
        self.state = IDLE
        audio = self.recorder.stop()
        sounds.play("stop")
        threading.Thread(target=self._process, args=(audio, self._edit_mode, self._target),
                         daemon=True).start()

    def _process(self, audio, edit_mode: bool, target: tuple[str, str]) -> None:
        with self._busy:
            seconds = len(audio) / config.SAMPLE_RATE
            if seconds < 0.35:
                if self.overlay:
                    self.overlay.hide()
                self.on_status("ready", "")
                return
            if self.overlay:
                self.overlay.show("working")
            self.on_status("working", "")
            t0 = time.time()
            try:
                raw = self.transcriber.transcribe(audio)
            except Exception as exc:
                config.log(f"transcribe failed: {exc}")
                self._flash("Couldn't transcribe that")
                return
            t_asr = time.time() - t0
            if not raw:
                self._flash("Didn't catch that")
                return

            app_name, title = target
            if edit_mode:
                self._run_edit(raw, app_name, title, seconds, t0)
                return

            kind = context.classify(app_name, title)
            style = {"messages": config.STYLE_MESSAGES, "email": config.STYLE_EMAIL}.get(
                kind, config.STYLE_OTHER)
            from .formatter import apply_snippets

            text, how = cleanup.clean(raw, style)
            text = apply_snippets(text, config.SNIPPETS)
            total_ms = int((time.time() - t0) * 1000)
            inject_text(text)
            if self.overlay:
                self.overlay.hide()
            history.add(context.pretty_name(app_name, title), raw, text, seconds, total_ms, how)
            config.log(f"{seconds:.1f}s audio, asr {t_asr:.2f}s, total {total_ms}ms, {how}, {kind}/{style}")
            self.on_status("ready", "dictated")

    def _run_edit(self, instruction: str, app_name: str, title: str, seconds: float, t0: float) -> None:
        selection = read_selection()
        if not selection.strip():
            self._flash("Select some text first")
            return
        result = cleanup.command(selection, instruction)
        if not result:
            self._flash("Edit needs the AI cleanup running")
            return
        inject_text(result)
        if self.overlay:
            self.overlay.hide()
        total_ms = int((time.time() - t0) * 1000)
        history.add(context.pretty_name(app_name, title), instruction, result, seconds, total_ms, "edit")
        self.on_status("ready", "edited")

    def _flash(self, text: str) -> None:
        if self.overlay:
            self.overlay.flash(text)
        self.on_status("ready", text)
