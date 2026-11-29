"""Microphone capture into a 16kHz mono float32 buffer, with a live level meter."""

import threading

import numpy as np
import sounddevice as sd

from . import config


def list_microphones() -> list[str]:
    """Input device names on the MME host API (it resamples to 16kHz for us)."""
    names: list[str] = []
    try:
        for dev in sd.query_devices():
            if dev["max_input_channels"] > 0 and dev["hostapi"] == 0:
                name = dev["name"]
                if name not in names and "Sound Mapper" not in name:
                    names.append(name)
    except Exception:
        pass
    return names


def _device_index(name: str):
    if not name:
        return None
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0 and dev["hostapi"] == 0 and dev["name"] == name:
            return i
    return None  # unplugged: fall back to the default mic


class Recorder:
    def __init__(self, sample_rate: int = config.SAMPLE_RATE):
        self.sample_rate = sample_rate
        self._chunks: list[np.ndarray] = []
        self._samples = 0
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self._level = 0.0

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def level(self) -> float:
        """0..1 loudness of the most recent audio, for the waveform."""
        return self._level

    def start(self) -> None:
        if self._stream is not None:
            return
        self._chunks = []
        self._samples = 0
        self._level = 0.0
        cap = config.MAX_RECORD_SECONDS * self.sample_rate

        def callback(indata, frames, time_info, status):
            mono = indata[:, 0]
            rms = float(np.sqrt(np.mean(mono * mono))) if len(mono) else 0.0
            # perceptual curve: quiet speech still moves the bars
            self._level = min(1.0, (rms * 14) ** 0.6)
            with self._lock:
                if self._samples < cap:
                    self._chunks.append(mono.copy())
                    self._samples += len(mono)

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=config.CHANNELS,
            dtype="float32",
            blocksize=int(self.sample_rate * 0.03),
            device=_device_index(config.MIC_DEVICE),
            callback=callback,
        )
        self._stream.start()

    def stop(self) -> np.ndarray:
        """Stop capture and return the recorded audio."""
        if self._stream is None:
            return np.zeros(0, dtype=np.float32)
        try:
            self._stream.stop()
            self._stream.close()
        finally:
            self._stream = None
            self._level = 0.0
        with self._lock:
            audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
            self._chunks = []
        return audio
