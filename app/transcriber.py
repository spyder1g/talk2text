"""Speech to text with faster-whisper: GPU (large-v3-turbo) when available, CPU fallback.

The GPU path needs NVIDIA's cuBLAS + cuDNN DLLs and the turbo model. From source
they come from the pip packages; in the exe they are the "fast engine" the user
downloads once (see downloads.py). Without them the bundled small model runs on
the processor, so a fresh PC can dictate straight away.
"""

import os
import sys
import time
from pathlib import Path

import numpy as np

from . import config

_BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))

# Things whisper "hears" in silence. Dropped when the audio was barely speech.
_HALLUCINATIONS = {
    "you", "thank you", "thanks", "thank you very much", "thanks for watching",
    "thank you for watching", "bye", "okay", "so", "the end", ".",
}


def _register_cuda_dlls() -> None:
    from .downloads import gpu_lib_dirs

    for d in gpu_lib_dirs():
        try:
            os.add_dll_directory(str(d))
        except OSError:
            pass
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


def gpu_available() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


class Transcriber:
    def __init__(self):
        self._model = None
        self.device = ""        # "cuda" / "cpu" once loaded
        self.model_name = ""
        self.load_seconds = 0.0

    @property
    def ready(self) -> bool:
        return self._model is not None

    def describe(self) -> str:
        if not self._model:
            return "Loading"
        where = "graphics card" if self.device == "cuda" else "processor"
        return f"{self.model_name} on your {where}"

    @staticmethod
    def _local(name: str) -> str | None:
        """Bundled copy, then downloaded copy. Never a silent multi-GB download."""
        for base in (_BASE / "assets" / "models", config.MODELS_DIR):
            path = base / f"faster-whisper-{name}"
            if (path / "model.bin").exists():
                return str(path)
        return None

    def load(self) -> None:
        from faster_whisper import WhisperModel

        from .downloads import gpu_libs_present

        t0 = time.time()
        gpu_src = self._local(config.GPU_MODEL)
        want_gpu = (config.ENGINE in ("auto", "gpu") and gpu_src and gpu_libs_present()
                    and gpu_available())
        if want_gpu:
            try:
                _register_cuda_dlls()
                model = WhisperModel(gpu_src, device="cuda", compute_type="float16")
                self._warm(model)  # cuDNN failures only show up on first inference
                self._model, self.device, self.model_name = model, "cuda", config.GPU_MODEL
                self.load_seconds = time.time() - t0
                return
            except Exception as exc:
                config.log(f"gpu load failed, using cpu: {exc}")
        model = WhisperModel(self._local(config.CPU_MODEL) or config.CPU_MODEL,
                             device="cpu", compute_type="int8")
        self._warm(model)
        self._model, self.device, self.model_name = model, "cpu", config.CPU_MODEL
        self.load_seconds = time.time() - t0

    @staticmethod
    def _warm(model) -> None:
        silence = np.zeros(config.SAMPLE_RATE, dtype=np.float32)
        list(model.transcribe(silence, language="en", beam_size=1)[0])

    @staticmethod
    def _prompt() -> str | None:
        # Whisper treats the prompt as "text that came before"; a word list biases
        # spelling of names without being read out as speech.
        words = [w for w in config.DICTIONARY if w.strip()][:80]
        return (", ".join(words) + ".") if words else None

    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size == 0 or self._model is None:
            return ""
        segments, _info = self._model.transcribe(
            audio,
            language="en",
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=False,
            initial_prompt=self._prompt(),
        )
        kept = [s.text.strip() for s in segments if s.no_speech_prob < 0.7]
        text = " ".join(kept).strip()
        if self._looks_hallucinated(text, audio):
            return ""
        return text

    @staticmethod
    def _looks_hallucinated(text: str, audio: np.ndarray) -> bool:
        norm = text.lower().strip(" .!?,")
        if norm in _HALLUCINATIONS:
            loud = float(np.sqrt(np.mean(audio * audio))) if audio.size else 0.0
            return loud < 0.008
        return False
