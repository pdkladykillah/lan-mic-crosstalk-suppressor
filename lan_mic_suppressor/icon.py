"""App icon, drawn in code so the package needs no image file.

The picture: a white microphone on a tile that fades from green (your mic,
the Local meter colour) to blue (the other PC, the Remote meter colour).
Sound waves arrive from the left and stop at an amber shield in front of
the microphone: the neighbour's voice is kept out. Below 64 px the waves
and the shield are left out so the microphone stays readable.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)

_GREEN = (52, 186, 108)
_BLUE = (31, 98, 170)
_WHITE = (255, 255, 255, 255)
_AMBER = (255, 184, 64, 255)
_SHADOW = (8, 20, 30, 90)


def _gradient(size: int) -> Image.Image:
    """Diagonal green-to-blue fill, top left to bottom right."""
    ramp = Image.new("L", (size, size))
    span = max(1, 2 * (size - 1))
    ramp.putdata([(x + y) * 255 // span for y in range(size) for x in range(size)])
    a = Image.new("RGBA", (size, size), _GREEN + (255,))
    b = Image.new("RGBA", (size, size), _BLUE + (255,))
    return Image.composite(b, a, ramp)


def _draw(size: int, detail: bool) -> Image.Image:
    """Draw on a 256-unit grid scaled to `size` (size is already supersampled)."""
    s = size / 256.0

    def box(x0, y0, x1, y1):
        return (x0 * s, y0 * s, x1 * s, y1 * s)

    def w(units):
        return max(1, round(units * s))

    # Tile with rounded corners.
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box(8, 8, 248, 248), radius=58 * s, fill=255)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    image.paste(_gradient(size), mask=mask)

    # Microphone: larger and centred when the waves and shield are left out.
    cx, half, stroke, top = (166, 25, 14, 50) if detail else (128, 36, 22, 30)
    yoke = half + (20 if detail else 24)
    bottom = top + 4 * half
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box(cx - half, top, cx + half, bottom), radius=half * s, fill=_WHITE)
    mid = bottom - half  # the yoke hugs the round bottom of the capsule
    d.arc(box(cx - yoke, mid - yoke, cx + yoke, mid + yoke), start=0, end=180, fill=_WHITE, width=w(stroke))
    foot = mid + yoke + (22 if detail else 18)
    d.line(box(cx, mid + yoke - stroke / 2, cx, foot), fill=_WHITE, width=w(stroke))
    d.rounded_rectangle(box(cx - yoke * 0.65, foot - stroke / 2, cx + yoke * 0.65, foot + stroke / 2),
                        radius=stroke / 2 * s, fill=_WHITE)

    if detail:
        # Grille slots on the capsule.
        for y in (top + 28, top + 46, top + 64):
            d.rounded_rectangle(box(cx - 12, y, cx + 12, y + 7), radius=3.5 * s, fill=_BLUE + (120,))
        # Incoming waves from the neighbour, fainter the farther out.
        wy = top + 2 * half
        for radius, alpha in ((44, 140), (66, 220)):
            d.arc(box(6 - radius, wy - radius, 6 + radius, wy + radius),
                  start=-36, end=36, fill=(255, 255, 255, alpha), width=w(11))
        # The shield that stops them: an amber bracket in front of the mic.
        r = yoke + 22
        d.arc(box(cx - r, wy - r, cx + r, wy + r), start=146, end=214, fill=_AMBER, width=w(14))

    # A faint drop shadow under the white shapes lifts them off the gradient.
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow.putalpha(layer.getchannel("A").point(lambda v: v * _SHADOW[3] // 255))
    shadow = Image.composite(Image.new("RGBA", (size, size), _SHADOW[:3] + (255,)), shadow, shadow.getchannel("A"))
    offset = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset.paste(shadow, (0, max(1, round(4 * s))))
    image.alpha_composite(Image.composite(offset, Image.new("RGBA", (size, size)), mask))
    image.alpha_composite(layer)
    return image


def make_icon_image(size: int = 64) -> Image.Image:
    """The icon at `size` px, drawn at 4x and scaled down for smooth edges."""
    big = _draw(size * 4, detail=size >= 64)
    return big.resize((size, size), Image.Resampling.LANCZOS)


def write_ico(path: Path | str) -> Path:
    """Write a multi-size .ico, each size drawn on its own (not one image scaled)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    images = [make_icon_image(n) for n in ICO_SIZES]
    images[-1].save(path, format="ICO", sizes=[(n, n) for n in ICO_SIZES], append_images=images[:-1])
    return path


_window_ico: Path | None = None


def apply_window_icon(window) -> None:
    """Set the title bar and taskbar icon of a Tk window. Best effort.

    customtkinter replaces the icon with its own 200 ms after a window opens
    unless `iconbitmap` was called first, so call this in the window's
    constructor. Tk needs a file, so the .ico is written once to the temp dir.
    """
    global _window_ico
    if os.name != "nt":
        return
    try:
        if _window_ico is None or not _window_ico.exists():
            _window_ico = write_ico(Path(tempfile.gettempdir()) / "lan-mic-crosstalk-suppressor" / "icon.ico")
        window.iconbitmap(str(_window_ico))
    except Exception:  # a missing icon must never stop the app
        pass
