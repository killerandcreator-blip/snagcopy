"""Clipboard helper for SnagCopy (Unicode text only)."""

from __future__ import annotations

import logging
import time
from typing import Tuple

from .winapi import get_clipboard_text, set_clipboard_text

log = logging.getLogger(__name__)

__all__ = ["copy_text", "get_clipboard_text"]

# The clipboard is a shared, single-owner resource. Another program (a
# clipboard manager, remote desktop, a browser copying in the background) can
# briefly open it between our OpenClipboard() and SetClipboardData() calls,
# which Windows reports as "clipboard not open". A short whole-operation
# retry makes the copy reliable without blocking the UI for long.
COPY_ATTEMPTS = 3
COPY_RETRY_DELAY_S = 0.03


def copy_text(text: str) -> Tuple[bool, str]:
    """Copy ``text`` to the Windows clipboard. Returns ``(ok, error_message)``."""
    if not text:
        return False, "There is no text to copy."
    error = ""
    for attempt in range(COPY_ATTEMPTS):
        ok, error = set_clipboard_text(text)
        if ok:
            log.info(
                "Copied %d characters to the clipboard%s",
                len(text),
                "" if attempt == 0 else f" (attempt {attempt + 1})",
            )
            return True, ""
        if attempt + 1 < COPY_ATTEMPTS:
            log.debug("Clipboard copy attempt %d failed (%s); retrying", attempt + 1, error)
            time.sleep(COPY_RETRY_DELAY_S * (attempt + 1))
    log.error("Clipboard copy failed: %s", error)
    return False, error
