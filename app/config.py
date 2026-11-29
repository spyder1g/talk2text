"""Settings for Talk2Text.

Defaults live here; user overrides persist to %LOCALAPPDATA%/Talk2Text/settings.json
(edited in the app window). Other modules read these as module attributes, so
applying a change is: set attribute -> config.save().

Everything the app writes (settings, history, log, downloaded models and GPU
libraries) lives in %LOCALAPPDATA%\\Talk2Text: per machine, never synced.
"""

import json
import os
from pathlib import Path

# --- talking -----------------------------------------------------------------
# Hold to talk; a quick tap locks hands-free mode (tap again to finish).
HOTKEY = "`"
CANCEL_KEY = "esc"
SUPPRESS_HOTKEY = True        # don't let the talk key type its own character
TAP_SECONDS = 0.30            # releases faster than this count as a tap
MAX_RECORD_SECONDS = 360
MIC_DEVICE = ""               # "" = Windows default microphone

# --- speech engine -------------------------------------------------------------
ENGINE = "auto"               # auto (GPU when it works) / gpu / cpu
GPU_MODEL = "large-v3-turbo"
CPU_MODEL = "base.en"

# --- cleanup -------------------------------------------------------------------
AI_CLEANUP = True             # local LLM pass via Ollama; falls back to rules
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "qwen2.5:3b"

# Writing style per kind of app: formal / casual / very_casual
STYLE_MESSAGES = "casual"
STYLE_EMAIL = "formal"
STYLE_OTHER = "formal"

# Words that must come out spelled exactly like this (names, brands, slang).
DICTIONARY: list = []

# Say the trigger, get the text: [[trigger, expansion], ...]
SNIPPETS: list = []

# Filler words the rule-based fallback strips.
FILLERS = ["um", "uh", "uhm", "erm", "hmm", "you know"]

# --- app -----------------------------------------------------------------------
SOUNDS = True
SHOW_OVERLAY = True
OVERLAY_POS: list = []      # [centre x, bottom y] in screen pixels; [] = bottom centre
DARK_MODE = True
LAUNCH_AT_LOGIN = False

SAMPLE_RATE = 16000
CHANNELS = 1

USER_KEYS = [
    "HOTKEY", "CANCEL_KEY", "SUPPRESS_HOTKEY", "TAP_SECONDS", "MAX_RECORD_SECONDS",
    "MIC_DEVICE", "ENGINE", "GPU_MODEL", "CPU_MODEL", "AI_CLEANUP", "OLLAMA_URL",
    "OLLAMA_MODEL", "STYLE_MESSAGES", "STYLE_EMAIL", "STYLE_OTHER", "DICTIONARY",
    "SNIPPETS", "FILLERS", "SOUNDS", "SHOW_OVERLAY", "OVERLAY_POS", "DARK_MODE", "LAUNCH_AT_LOGIN",
]

DEFAULTS = {k: globals()[k] for k in USER_KEYS}

_LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
# T2T_DATA_DIR (or the old AQUA_DATA_DIR) points tests at a throwaway folder
_OVERRIDE = os.environ.get("T2T_DATA_DIR") or os.environ.get("AQUA_DATA_DIR")
DATA_DIR = Path(_OVERRIDE) if _OVERRIDE else _LOCAL / "Talk2Text"
SETTINGS_DIR = DATA_DIR
SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.db"
LOG_FILE = DATA_DIR / "talk2text.log"
MODELS_DIR = DATA_DIR / "models"
GPU_DIR = DATA_DIR / "gpu"

# Before Talk2Text this app was "Aqua Local", with data in %APPDATA%\AquaLocal
_OLD_DATA = Path(os.environ.get("APPDATA") or Path.home()) / "AquaLocal"
_OLD_INSTALL = _LOCAL / "Programs" / "AquaLocal"
MIGRATED = False


def migrate_from_aqua() -> None:
    """Carry settings, history, the turbo model and GPU libraries over from Aqua Local."""
    global MIGRATED
    import shutil

    if _OVERRIDE or SETTINGS_FILE.exists() or not _OLD_DATA.is_dir():
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        for name in ("settings.json", "history.db"):
            if (_OLD_DATA / name).exists():
                shutil.copy2(_OLD_DATA / name, DATA_DIR / name)
        old_models = _OLD_DATA / "models"
        if old_models.is_dir():
            MODELS_DIR.mkdir(parents=True, exist_ok=True)
            for child in old_models.iterdir():
                if not (MODELS_DIR / child.name).exists():
                    shutil.move(str(child), str(MODELS_DIR / child.name))
        old_gpu = _OLD_INSTALL / "_internal" / "nvidia_dlls"
        if old_gpu.is_dir() and not GPU_DIR.exists():
            shutil.move(str(old_gpu), str(GPU_DIR))
        MIGRATED = True
    except OSError as exc:
        log(f"migration from Aqua Local stopped early: {exc}")


def load() -> None:
    try:
        # utf-8-sig: tolerate a BOM if the file was edited by PowerShell
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return
    # v1 kept the word list under CUSTOM_VOCAB and used MODEL_SIZE for the CPU model
    if "DICTIONARY" not in data and isinstance(data.get("CUSTOM_VOCAB"), list):
        data["DICTIONARY"] = data["CUSTOM_VOCAB"]
    if "CPU_MODEL" not in data and isinstance(data.get("MODEL_SIZE"), str):
        data["CPU_MODEL"] = data["MODEL_SIZE"]
    for key, value in data.items():
        if key not in USER_KEYS:
            continue
        default = DEFAULTS[key]
        if type(value) is type(default) or (
            isinstance(default, float) and isinstance(value, int)
        ):
            globals()[key] = value


def save() -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({k: globals()[k] for k in USER_KEYS}, indent=2), encoding="utf-8"
    )
    tmp.replace(SETTINGS_FILE)


def restore_defaults() -> None:
    for key, value in DEFAULTS.items():
        globals()[key] = value


def log(msg: str) -> None:
    """Small rolling log so 'it did nothing' reports are diagnosable."""
    try:
        import time

        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 512 * 1024:
            LOG_FILE.unlink()
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


migrate_from_aqua()
FIRST_RUN = not SETTINGS_FILE.exists()   # brand new install: open the menu once
load()
