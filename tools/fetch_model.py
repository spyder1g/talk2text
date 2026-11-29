"""Download the whisper model into assets/models so the exe ships offline-ready."""

import pathlib
import sys

from huggingface_hub import snapshot_download

MODEL = "base.en"
ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"


def main() -> None:
    target = ASSETS / "models" / f"faster-whisper-{MODEL}"
    snapshot_download(
        f"Systran/faster-whisper-{MODEL}",
        local_dir=target,
        allow_patterns=["*.bin", "*.json", "*.txt"],
    )
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
    print(f"bundled {MODEL} at {target} ({size / 1048576:.0f} MB)")


if __name__ == "__main__":
    sys.exit(main())
