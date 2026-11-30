"""Draw Temp Tracker's tab icons and app icon.

Needs Pillow, which Temp Tracker itself doesn't:

    python tools/make_icons.py

Writes `temptracker/src/temptracker/resources/{now,people,settings}.png` (single-color
glyphs that Android tints) and every size of `temptracker/icons/temptracker-*.png`
that Briefcase's Android template wants.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent / "temptracker"
PURPLE = (0x5B, 0x2A, 0x8C, 255)
MAGENTA = (0x8E, 0x1C, 0x6C, 255)
WHITE = (255, 255, 255, 255)
S = 1024  # Draw big, then shrink, for smooth edges.


def mask() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("L", (S, S), 0)
    return image, ImageDraw.Draw(image)


def thermometer(scale: float = 1.0) -> tuple[Image.Image, Image.Image]:
    """An outlined thermometer, as (outline, mercury) masks, centred."""

    def body(grow: float) -> Image.Image:
        image, draw = mask()
        cx, w, top, bulb_y, bulb_r = S / 2, 150 * scale, S / 2 - 400 * scale, S / 2 + 250 * scale, 150 * scale
        draw.rounded_rectangle(
            (cx - w / 2 - grow, top - grow, cx + w / 2 + grow, bulb_y), radius=w / 2 + grow, fill=255
        )
        draw.ellipse((cx - bulb_r - grow, bulb_y - bulb_r - grow, cx + bulb_r + grow, bulb_y + bulb_r + grow), fill=255)
        return image

    stroke = 52 * scale
    outline = ImageChops.subtract(body(0), body(-stroke))
    mercury, draw = mask()
    cx, bulb_y = S / 2, S / 2 + 250 * scale
    draw.ellipse((cx - 72 * scale, bulb_y - 72 * scale, cx + 72 * scale, bulb_y + 72 * scale), fill=255)
    draw.rounded_rectangle((cx - 24 * scale, S / 2 - 150 * scale, cx + 24 * scale, bulb_y), radius=24 * scale, fill=255)
    return outline, mercury


def people() -> Image.Image:
    def person(cx: float, head_y: float, r: float) -> Image.Image:
        image, draw = mask()
        draw.ellipse((cx - r, head_y - r, cx + r, head_y + r), fill=255)
        shoulders = 2.1 * r
        draw.ellipse((cx - shoulders, head_y + 1.35 * r, cx + shoulders, head_y + 1.35 * r + 2.6 * r), fill=255)
        draw.rectangle((0, 860, S, S), fill=0)  # Flat base.
        return image

    back = person(670, 330, 118)
    front = person(410, 390, 138)
    gap = front.filter(ImageFilter.MaxFilter(41))  # Separates the two people.
    return ImageChops.lighter(ImageChops.subtract(back, gap), front)


def gear() -> Image.Image:
    image, draw = mask()
    cx = cy = S / 2
    draw.ellipse((cx - 300, cy - 300, cx + 300, cy + 300), fill=255)
    for i in range(8):
        angle = i * math.pi / 4
        # A tooth: a short wide rectangle pointing outwards.
        corners = [(-75, 250), (75, 250), (62, 410), (-62, 410)]
        points = [
            (cx + x * math.cos(angle) - y * math.sin(angle), cy + x * math.sin(angle) + y * math.cos(angle))
            for x, y in corners
        ]
        draw.polygon(points, fill=255)
    draw.ellipse((cx - 130, cy - 130, cx + 130, cy + 130), fill=0)
    return image


def shrink(image: Image.Image, size: int) -> Image.Image:
    return image.resize((size, size), Image.LANCZOS)


def glyph(m: Image.Image, color=(0, 0, 0, 255)) -> Image.Image:
    out = Image.new("RGBA", (S, S), color)
    out.putalpha(m)
    return out


def tab_icons() -> None:
    folder = ROOT / "src" / "temptracker" / "resources"
    folder.mkdir(exist_ok=True)
    outline, mercury = thermometer()
    for name, m in {
        "now": ImageChops.lighter(outline, mercury),
        "people": people(),
        "settings": gear(),
    }.items():
        shrink(glyph(m), 128).save(folder / f"{name}.png")


def app_icon(shape: str) -> Image.Image:
    """The full icon on a purple background: 'round', 'square', or 'adaptive'
    (no background, glyph inside Android's safe zone)."""
    adaptive = shape == "adaptive"
    outline, mercury = thermometer(scale=0.72 if adaptive else 0.9)
    image = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    if not adaptive:
        draw = ImageDraw.Draw(image)
        if shape == "round":
            draw.ellipse((0, 0, S - 1, S - 1), fill=PURPLE)
        else:
            draw.rounded_rectangle((0, 0, S - 1, S - 1), radius=S * 0.22, fill=PURPLE)
    image.alpha_composite(glyph(outline, WHITE))
    image.alpha_composite(glyph(mercury, MAGENTA if adaptive else WHITE))
    return image


def app_icons() -> None:
    folder = ROOT / "icons"
    folder.mkdir(exist_ok=True)
    sizes = {
        "round": [48, 72, 96, 144, 192],
        "square": [48, 72, 96, 144, 192, 320, 480, 640, 960, 1280],
        "adaptive": [108, 162, 216, 324, 432],
    }
    for shape, shape_sizes in sizes.items():
        image = app_icon(shape)
        for size in shape_sizes:
            shrink(image, size).save(folder / f"temptracker-{shape}-{size}.png")


if __name__ == "__main__":
    tab_icons()
    app_icons()
