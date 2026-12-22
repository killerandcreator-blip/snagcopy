"""Environment and engine report used by ``--diagnose`` and for troubleshooting."""

from __future__ import annotations

import platform
import sys
from typing import Any, Dict

from . import __version__, config, ocr, winapi


def collect(cfg: Dict[str, Any]) -> str:
    lines = [
        f"SnagCopy {__version__}",
        f"Python {sys.version.split()[0]} on {platform.platform()}",
        f"Windows build: {platform.version()}",
    ]
    left, top, width, height = winapi.virtual_screen_rect()
    lines.append(f"Virtual screen: {width}x{height} at ({left}, {top})")
    lines.append("")
    lines.append(ocr.diagnostics(cfg))
    lines.append("")
    lines.append(f"Settings file: {config.config_path()}")
    lines.append(f"Log file:      {config.log_path()}")
    return "\n".join(lines)
