"""System tray icon and menu for SnagCopy (pystray)."""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

import pystray

from .icon import make_icon

log = logging.getLogger(__name__)


class TrayIcon:
    """Runs the tray icon in its own thread; menu clicks call the given hooks.

    The hooks run on pystray's thread, so they must only post work to the
    main thread (SnagCopy's hooks enqueue callables).
    """

    def __init__(
        self,
        hotkey_label: str,
        on_extract: Callable[[], None],
        on_settings: Callable[[], None],
        on_exit: Callable[[], None],
        on_history: Optional[Callable[[], None]] = None,
    ) -> None:
        self._hotkey_label = hotkey_label
        self._on_extract = on_extract
        self._on_history = on_history
        self._on_settings = on_settings
        self._on_exit = on_exit
        self._icon = pystray.Icon(
            "SnagCopy",
            make_icon(64),
            f"SnagCopy ({hotkey_label})",
            menu=self._build_menu(),
        )
        self._thread: Optional[threading.Thread] = None

    def _build_menu(self) -> pystray.Menu:
        items = [
            pystray.MenuItem(
                lambda item: f"Extract Text  ({self._hotkey_label})",
                self._extract,
                default=True,
            ),
        ]
        if self._on_history is not None:
            items.append(pystray.MenuItem("History\u2026", self._history))
        items.extend(
            [
                pystray.MenuItem("Settings\u2026", self._settings),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Exit", self._exit),
            ]
        )
        return pystray.Menu(*items)

    # -- menu handlers (pystray thread) ----------------------------------
    def _extract(self, icon=None, item=None) -> None:
        self._on_extract()

    def _history(self, icon=None, item=None) -> None:
        if self._on_history is not None:
            self._on_history()

    def _settings(self, icon=None, item=None) -> None:
        self._on_settings()

    def _exit(self, icon=None, item=None) -> None:
        self._on_exit()

    # -- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="SnagCopyTray", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._icon.run()
        except Exception:
            log.exception("The tray icon stopped unexpectedly")

    def update_hotkey(self, hotkey_label: str) -> None:
        self._hotkey_label = hotkey_label
        try:
            self._icon.title = f"SnagCopy ({hotkey_label})"
            self._icon.update_menu()
        except Exception:
            log.debug("Could not refresh tray menu", exc_info=True)

    def notify(self, message: str, title: str = "SnagCopy") -> None:
        """Show a native balloon/toast through the tray icon (best effort)."""
        try:
            self._icon.notify(message, title)
        except Exception:
            log.debug("Tray notification failed", exc_info=True)

    def stop(self) -> None:
        try:
            self._icon.visible = False
        except Exception:
            pass
        try:
            self._icon.stop()
        except Exception:
            pass
