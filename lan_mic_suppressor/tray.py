"""System tray icon. Menu callbacks run on pystray's thread, so they only
put a command on a queue that the Tk thread drains."""

from __future__ import annotations

import queue

import pystray
from PIL import Image, ImageDraw

from .i18n import t


def make_icon_image(size: int = 64) -> Image.Image:
    """A microphone on a green disc, drawn here so no image file is needed."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    s = size / 64.0
    white = (255, 255, 255, 255)
    draw.ellipse((2 * s, 2 * s, 62 * s, 62 * s), fill=(46, 157, 91, 255))
    draw.rounded_rectangle((25 * s, 12 * s, 39 * s, 36 * s), radius=7 * s, fill=white)
    draw.arc((18 * s, 20 * s, 46 * s, 44 * s), start=0, end=180, fill=white, width=max(1, round(3 * s)))
    draw.line((32 * s, 44 * s, 32 * s, 51 * s), fill=white, width=max(1, round(3 * s)))
    draw.line((24 * s, 51 * s, 40 * s, 51 * s), fill=white, width=max(1, round(3 * s)))
    return image


class Tray:
    def __init__(self, events: "queue.Queue[str]", title: str) -> None:
        # Texts are functions so the menu follows a language change.
        menu = pystray.Menu(
            pystray.MenuItem(lambda _item: t("tray.show"), lambda: events.put("show"), default=True),
            pystray.MenuItem(lambda _item: t("tray.toggle"), lambda: events.put("toggle")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda _item: t("tray.quit"), lambda: events.put("quit")),
        )
        self._icon = pystray.Icon("lan-mic-crosstalk-suppressor", make_icon_image(), title, menu)

    def start(self) -> None:
        self._icon.run_detached()

    def relabel(self) -> None:
        """Rebuild the menu after a language change."""
        try:
            self._icon.update_menu()
        except Exception:
            pass

    def notify(self, message: str) -> None:
        """Balloon near the tray icon. Best effort: not every shell supports it."""
        try:
            self._icon.notify(message, self._icon.title)
        except Exception:
            pass

    def stop(self) -> None:
        self._icon.stop()
