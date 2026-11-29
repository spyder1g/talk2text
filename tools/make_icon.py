"""Generate the Talk2Text icon: dark tile, voice bars on the left turning into text lines.

Drawn at 4x and downsampled so edges stay clean at every Windows icon size.
"""

import pathlib
import sys

from PIL import Image, ImageDraw

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"

TILE = (17, 17, 19)
ACCENT = (255, 106, 43)     # signal orange, same as the app accent
INK = (244, 244, 245)


def draw_icon(size: int = 1024) -> Image.Image:
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.23), fill=TILE)

    # three voice bars (orange), centred on the mid line
    bar_w = int(s * 0.072)
    gap = int(s * 0.046)
    mid = s // 2
    x = int(s * 0.15)
    for h in (0.30, 0.56, 0.40):
        hh = int(s * h)
        d.rounded_rectangle([x, mid - hh // 2, x + bar_w, mid + hh // 2],
                            radius=bar_w // 2, fill=ACCENT)
        x += bar_w + gap

    # two text lines (light), the second shorter, like a sentence wrapping
    line_h = bar_w
    lx = x + int(s * 0.035)
    right = int(s * 0.85)
    off = int(s * 0.04)
    d.rounded_rectangle([lx, mid - line_h - off, right, mid - off],
                        radius=line_h // 2, fill=INK)
    d.rounded_rectangle([lx, mid + off, lx + int((right - lx) * 0.62), mid + line_h + off],
                        radius=line_h // 2, fill=INK)
    return img.resize((size, size), Image.LANCZOS)


def main(out: pathlib.Path = ASSETS) -> None:
    out.mkdir(parents=True, exist_ok=True)
    icon = draw_icon()
    icon.resize((512, 512), Image.LANCZOS).save(out / "icon.png")
    if (out / "ui").is_dir():  # the menu page can only load files from its own folder
        icon.resize((64, 64), Image.LANCZOS).save(out / "ui" / "icon.png")
    icon.save(out / "icon.ico",
              sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48),
                     (64, 64), (128, 128), (256, 256)])
    print(f"wrote {out / 'icon.png'} and icon.ico")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ASSETS)
