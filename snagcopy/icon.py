"""Programmatically drawn SnagCopy icon (no image assets required)."""

from __future__ import annotations

from PIL import Image, ImageDraw

_BLUE = (37, 99, 235, 255)
_WHITE = (255, 255, 255, 255)


def make_icon(size: int = 64) -> Image.Image:
    """Return a square RGBA icon: a blue tile with scan brackets and text lines."""
    size = max(16, int(size))
    scale = 4
    side = size * scale
    image = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    radius = int(side * 0.24)
    draw.rounded_rectangle([0, 0, side - 1, side - 1], radius=radius, fill=_BLUE)

    # Scan-frame corner brackets
    margin = int(side * 0.23)
    arm = int(side * 0.15)
    stroke = max(2, int(side * 0.06))
    corners = (
        (margin, margin, 1, 1),
        (side - margin, margin, -1, 1),
        (margin, side - margin, 1, -1),
        (side - margin, side - margin, -1, -1),
    )
    for cx, cy, dx, dy in corners:
        draw.line([(cx, cy), (cx + dx * arm, cy)], fill=_WHITE, width=stroke)
        draw.line([(cx, cy), (cx, cy + dy * arm)], fill=_WHITE, width=stroke)

    # Three "text lines" in the middle
    line_height = int(side * 0.06)
    line_gap = int(side * 0.105)
    top = int(side * 0.41)
    left = int(side * 0.37)
    widths = (int(side * 0.27), int(side * 0.21), int(side * 0.15))
    for index, line_width in enumerate(widths):
        y = top + index * line_gap
        draw.rounded_rectangle(
            [left, y, left + line_width, y + line_height],
            radius=line_height // 2,
            fill=_WHITE,
        )

    return image.resize((size, size), Image.LANCZOS)


def save_ico(path: str, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    """Write a multi-resolution .ico file (used when packaging with PyInstaller)."""
    base = make_icon(256)
    base.save(path, format="ICO", sizes=[(s, s) for s in sizes])


if __name__ == "__main__":  # pragma: no cover - packaging helper
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "snagcopy.ico"
    save_ico(target)
    print(f"Wrote {target}")
