"""Before/after benchmark: v1 engine (base.en on CPU) vs v2 (large-v3-turbo on GPU).

Run:  py -3.14 -m tests.bench_engine <wav_dir>
<wav_dir> holds N.wav + N.txt (reference text) pairs, e.g. from tests/make_wavs.ps1.
Reports per-engine transcription time and word error rate against the reference.
"""

import re
import sys
import time
import wave
from pathlib import Path

import numpy as np

from app import transcriber as T
from app.config import MODELS_DIR


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", s.lower())


def wer(ref: list[str], hyp: list[str]) -> float:
    d = list(range(len(hyp) + 1))
    for i in range(1, len(ref) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(hyp) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (ref[i - 1] != hyp[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(hyp)] / max(1, len(ref))


def run(label, model, clips):
    errs, times = [], []
    for audio, ref in clips:
        t = time.time()
        segs, _ = model.transcribe(audio, language="en", beam_size=5, vad_filter=True,
                                   condition_on_previous_text=False)
        hyp = " ".join(s.text for s in segs)
        times.append(time.time() - t)
        errs.append(wer(words(ref), words(hyp)))
    audio_s = sum(len(a) for a, _ in clips) / 16000
    print(f"{label:34} avg {sum(times)/len(times):.2f}s per clip, "
          f"{sum(times)/audio_s*10:.2f}s per 10s of speech, word errors {100*sum(errs)/len(errs):.1f}%")


def main() -> None:
    d = Path(sys.argv[1])
    clips = [(load_wav(w), w.with_suffix(".txt").read_text(encoding="utf-8-sig"))
             for w in sorted(d.glob("*.wav"))]
    print(f"{len(clips)} clips, {sum(len(a) for a, _ in clips)/16000:.0f}s of speech")
    from faster_whisper import WhisperModel

    base = Path(__file__).resolve().parent.parent / "assets" / "models" / "faster-whisper-base.en"
    old = WhisperModel(str(base), device="cpu", compute_type="int8")
    T.Transcriber._warm(old)
    run("v1: base.en on processor", old, clips)
    del old
    T._register_cuda_dlls()
    new = WhisperModel(str(MODELS_DIR / "faster-whisper-large-v3-turbo"), device="cuda", compute_type="float16")
    T.Transcriber._warm(new)
    run("v2: large-v3-turbo on graphics card", new, clips)


if __name__ == "__main__":
    main()
