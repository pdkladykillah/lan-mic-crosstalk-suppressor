"""System tray icon. Menu callbacks run on pystray's thread, so they only
put a command on a queue that the Tk thread drains."""

from __future__ import annotations

import queue

import pystray
from .i18n import t
from .icon import make_icon_image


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
