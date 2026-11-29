"""End to end: wav clips -> real engine -> AI cleanup -> pasted into a live window.

Run:  py -3.14 -m tests.test_e2e <wav_dir>
Uses a throwaway data folder (T2T_DATA_DIR) so real history isn't touched.
Drives the Controller's own key handlers, so hold / tap / hands-free / cancel
logic is exercised too; only the microphone is faked.
"""

import os
import sys
import tempfile
import threading
import time
import tkinter as tk
import wave
from pathlib import Path

import numpy as np

os.environ.setdefault("T2T_DATA_DIR", tempfile.mkdtemp(prefix="t2t_test_"))

from app import config, history  # noqa: E402
from app.controller import Controller  # noqa: E402


class FakeRecorder:
    def __init__(self):
        self.audio = np.zeros(0, np.float32)
        self.recording = False

    def level(self):
        return 0.5 if self.recording else 0.0

    def start(self):
        self.recording = True

    def stop(self):
        self.recording = False
        return self.audio


class Key:
    name = "`"


def load(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def main():
    clips = sorted(Path(sys.argv[1]).glob("*.wav"))[:4]
    root = tk.Tk()
    root.title("Talk2Text e2e target")
    root.geometry("700x400+200+200")
    box = tk.Text(root, font=("Segoe UI", 11), wrap="word")
    box.pack(fill="both", expand=True)
    results = {}

    def run():
        c = Controller()
        c.recorder = FakeRecorder()
        c._register = lambda: None   # don't grab the real hotkey during the test
        c._load()
        print("engine:", c.transcriber.describe(), f"(loaded in {c.transcriber.load_seconds:.1f}s)")

        def wait_idle():
            time.sleep(0.2)
            with c._busy:
                pass

        # 1) push-to-talk on each clip
        import ctypes

        def focus():
            # Windows won't always hand focus to a background process: retry until it sticks
            for _ in range(20):
                root.after(0, lambda: (root.lift(), root.focus_force(), box.focus_set()))
                time.sleep(0.15)
                if ctypes.windll.user32.GetForegroundWindow() == int(root.wm_frame(), 16):
                    return True
            return False

        for clip in clips:
            focus()
            before = box.get("1.0", "end-1c")
            c.recorder.audio = load(clip)
            c._on_press(Key()); time.sleep(0.45); c._on_release(Key())
            wait_idle(); time.sleep(0.5)
            pasted = box.get("1.0", "end-1c")[len(before):]
            box.insert("end", "\n")
            print(f"  ptt  {clip.name}: {pasted!r}")
            results[clip.name] = bool(pasted.strip())

        # 2) hands-free: quick tap starts, second tap finishes
        c.recorder.audio = load(clips[0])
        c._on_press(Key()); time.sleep(0.05); c._on_release(Key())
        locked = c.state == "locked" and c.recorder.recording
        time.sleep(0.6)
        c._on_press(Key()); c._on_release(Key())
        wait_idle(); time.sleep(0.5)
        results["hands-free"] = locked and c.state == "idle"
        print("  hands-free lock then finish:", results["hands-free"])

        # 3) cancel: nothing pasted
        before = box.get("1.0", "end-1c")
        c._on_press(Key()); time.sleep(0.4)
        c._on_cancel(Key()); c._on_release(Key())
        time.sleep(0.8)
        results["cancel"] = box.get("1.0", "end-1c") == before and c.state == "idle"
        print("  cancel pastes nothing:", results["cancel"])

        rows = history.recent()
        results["history"] = len(rows) == len(clips) + 1
        print(f"  history rows: {len(rows)}, stats: {history.stats()}")
        root.after(0, root.destroy)

    threading.Thread(target=run, daemon=True).start()
    root.mainloop()
    ok = all(results.values())
    print("\nALL PASS" if ok else f"\nFAILED: {[k for k, v in results.items() if not v]}")
    print("data dir:", config.SETTINGS_DIR)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
