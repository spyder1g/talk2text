"""Generate the app's UI sounds — soft, airy, Siri-style.

Recipe: pure sine fundamentals with a gentle chorus detune (no hard
overtones), a slow 35ms attack, a slight upward pitch glide into each
note, a long smooth decay, and a touch of faux reverb. Quiet by design.

start.wav  — two rising notes ("I'm listening")
stop.wav   — two falling notes ("got it")
cancel.wav — one low note ("never mind")
"""

import pathlib
import wave

import numpy as np

RATE = 44100
SOUNDS = pathlib.Path(__file__).resolve().parent.parent / "assets" / "sounds"


def note(freq: float, dur: float, volume: float = 0.15) -> np.ndarray:
    n = int(RATE * dur)
    t = np.linspace(0, dur, n, endpoint=False)

    # slight upward glide into the note (starts 2% flat, settles by 70ms)
    glide = freq * (1 - 0.02 * np.exp(-t / 0.05))

    # chorus: three barely-detuned sines = warm, breathy, not "beepy"
    tone = np.zeros(n)
    for detune in (0.9975, 1.0, 1.0025):
        phase = 2 * np.pi * np.cumsum(glide * detune) / RATE
        tone += np.sin(phase)
    tone /= 3

    # slow raised-cosine attack (35ms) + long smooth decay
    attack = 0.5 - 0.5 * np.cos(np.pi * np.minimum(t / 0.035, 1.0))
    decay = np.exp(-t / (dur * 0.45))
    return (tone * attack * decay * volume).astype(np.float32)


def reverb(audio: np.ndarray) -> np.ndarray:
    """Tiny faux-reverb: two soft decaying echoes, then a fade-out tail."""
    tail = int(RATE * 0.25)
    out = np.concatenate([audio, np.zeros(tail, dtype=np.float32)])
    for delay_s, gain in ((0.08, 0.28), (0.17, 0.12)):
        d = int(RATE * delay_s)
        out[d:d + len(audio)] += audio * gain
    fade = int(RATE * 0.06)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out


def sequence(freqs: list[float], gap: float = 0.13, dur: float = 0.38) -> np.ndarray:
    total = int(RATE * (gap * (len(freqs) - 1) + dur))
    out = np.zeros(total, dtype=np.float32)
    for i, f in enumerate(freqs):
        seg = note(f, dur)
        start = int(RATE * gap * i)
        out[start:start + len(seg)] += seg
    return reverb(out)


def write(name: str, audio: np.ndarray) -> None:
    SOUNDS.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(SOUNDS / name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    print(f"wrote {SOUNDS / name}")


def main() -> None:
    write("start.wav", sequence([587.33, 783.99]))   # D5 -> G5, soft rise
    write("stop.wav", sequence([783.99, 587.33]))    # G5 -> D5, soft fall
    write("cancel.wav", sequence([293.66]))          # lone D4, hushed


if __name__ == "__main__":
    main()
