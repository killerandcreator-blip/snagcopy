"""Generate the MSIX / Microsoft Store tile assets for SnagCopy.

Run from the project root:

    .venv\\Scripts\\python.exe packaging\\generate_assets.py

The PNGs are written to packaging\\msix\\Assets and are checked in so the
package can be rebuilt without Pillow if needed.
"""

from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from snagcopy.icon import make_icon  # noqa: E402

OUT_DIR = os.path.join(PROJECT_DIR, "packaging", "msix", "Assets")
BLUE = (37, 99, 235, 255)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for name in ("seguisb.ttf", "segoeui.ttf", "arialbd.ttf"):
        path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name)
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def square_asset(size: int, icon_size: int) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    icon = make_icon(icon_size)
    offset = (size - icon_size) // 2
    canvas.alpha_composite(icon, (offset, offset))
    return canvas


def wide_asset() -> Image.Image:
    width, height = 310, 150
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([0, 0, width - 1, height - 1], radius=22, fill=BLUE)
    icon = make_icon(86)
    canvas.alpha_composite(icon, (18, (height - 86) // 2))
    label = "SnagCopy"
    font = _font(34)
    box = draw.textbbox((0, 0), label, font=font)
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    x = 18 + 86 + 14
    y = (height - text_h) // 2 - box[1]
    draw.text((x, y), label, font=font, fill=(255, 255, 255, 255))
    return canvas


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    assets = {
        "Square44x44Logo.png": square_asset(44, 44),
        "Square71x71Logo.png": square_asset(71, 64),
        "Square150x150Logo.png": square_asset(150, 128),
        "Square310x310Logo.png": square_asset(310, 268),
        "StoreLogo.png": square_asset(50, 44),
        "Wide310x150Logo.png": wide_asset(),
    }
    for name, image in assets.items():
        target = os.path.join(OUT_DIR, name)
        image.save(target, format="PNG")
        print(f"Wrote {target} ({image.size[0]}x{image.size[1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
