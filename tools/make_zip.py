"""Zip the built app folder for friends, refusing anything personal.

The build only contains code and assets (settings, history and models live in
%LOCALAPPDATA%\\Talk2Text), but this checks anyway before the zip goes out.
"""

import sys
import zipfile
from pathlib import Path

BLOCKED = ("settings.json", "history.db", ".log", ".env", "secret", "credential")


def main(src: str, dest: str) -> None:
    root = Path(src)
    if not (root / "Talk2Text.exe").exists():
        sys.exit(f"no Talk2Text.exe in {root}")
    # stray bytecode caches carry the builder's own file paths (C:\Users\<name>\...)
    files = [p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    bad = [p for p in files if any(b in p.name.lower() for b in BLOCKED)]
    if bad:
        sys.exit("refusing to zip personal files: " + ", ".join(str(p) for p in bad[:5]))
    home = str(Path.home())
    needles = {home.encode(), home.replace("\\", "/").encode(), home.encode("utf-16-le")}
    leaks = []
    for p in files:
        if p.stat().st_size < 8 * 1048576 and "models" not in p.parts:
            data = p.read_bytes()
            if any(n in data for n in needles):
                leaks.append(p)
    if leaks:
        sys.exit("refusing to zip, these files contain your user folder path: "
                 + ", ".join(str(p.relative_to(root)) for p in leaks[:8]))
    out = Path(dest)
    tmp = out.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            zf.write(p, Path("Talk2Text") / p.relative_to(root))
    tmp.replace(out)
    raw = sum(p.stat().st_size for p in files)
    print(f"{out}: {len(files)} files, {raw / 1048576:.0f} MB unpacked, {out.stat().st_size / 1048576:.0f} MB zipped")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
