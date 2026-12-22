"""Settings, file locations and logging for SnagCopy.

Everything SnagCopy stores lives in ``%APPDATA%\\SnagCopy``:

* ``settings.json`` - user preferences
* ``history.json`` - the last 20 extracted texts, when history is enabled
* ``snagcopy.log`` - rotating diagnostic log (max 512 KB x 3 files)

Set the environment variable ``SNAGCOPY_DATA_DIR`` to override the folder
(used by the test-suite and by portable launchers).
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import tempfile
from pathlib import Path
from typing import Any, Dict

from . import APP_NAME
from .hotkey import normalize_hotkey

log = logging.getLogger(__name__)

#: Default settings. Every key here is also the complete set of accepted keys.
DEFAULTS: Dict[str, Any] = {
    "hotkey": "win+shift+x",
    "ocr_engine": "auto",  # auto | windows | tesseract
    "windows_ocr_language": "",  # empty = Windows user-profile languages
    "tesseract_lang": "eng",
    "tesseract_cmd": "",  # empty = auto-detect
    "auto_scale": True,  # upscale small selections before OCR
    "scale_factor": 2.0,  # used when auto_scale is False
    "invert_dark": True,  # invert light-on-dark captures
    "trim_trailing_blank": True,
    "show_notification": True,
    "notification_seconds": 2.2,
    "start_with_windows": False,
    "history_enabled": True,  # keep the last 20 extracted texts on this PC
}


def data_dir() -> Path:
    """Folder for settings and logs (created on demand)."""
    override = os.environ.get("SNAGCOPY_DATA_DIR")
    if override:
        return Path(override)
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def config_path() -> Path:
    return data_dir() / "settings.json"


def log_path() -> Path:
    return data_dir() / "snagcopy.log"


def history_path() -> Path:
    return data_dir() / "history.json"


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return default


def sanitize(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Return a complete, type-checked copy of ``raw`` merged over defaults."""
    out: Dict[str, Any] = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return out

    for key, default in DEFAULTS.items():
        if key not in raw:
            continue
        value = raw[key]
        if value is None:
            continue
        try:
            if isinstance(default, bool):
                out[key] = _as_bool(value, default)
            elif isinstance(default, float):
                out[key] = float(value)
            elif isinstance(default, str):
                out[key] = str(value).strip()
        except (TypeError, ValueError):
            out[key] = default

    out["scale_factor"] = min(4.0, max(1.0, out["scale_factor"]))
    out["notification_seconds"] = min(30.0, max(0.5, out["notification_seconds"]))
    if out["ocr_engine"] not in ("auto", "windows", "tesseract"):
        out["ocr_engine"] = "auto"
    if not out["tesseract_lang"]:
        out["tesseract_lang"] = "eng"
    try:
        out["hotkey"] = normalize_hotkey(out["hotkey"])
    except ValueError:
        out["hotkey"] = DEFAULTS["hotkey"]
    return out


class Config:
    """Tiny dict-like wrapper around ``settings.json``."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else config_path()
        self.data: Dict[str, Any] = dict(DEFAULTS)
        self.load()

    # -- mapping helpers -------------------------------------------------
    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def update(self, values: Dict[str, Any]) -> None:
        self.data.update(sanitize({**self.data, **values}))

    def snapshot(self) -> Dict[str, Any]:
        return dict(self.data)

    # -- persistence -----------------------------------------------------
    def load(self) -> None:
        self.data = dict(DEFAULTS)
        try:
            if not self.path.exists():
                return
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.data = sanitize(raw)
        except (OSError, ValueError) as exc:
            log.warning("Could not read settings from %s: %s - using defaults", self.path, exc)
            self.data = dict(DEFAULTS)

    def save(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.path)
            return True
        except OSError as exc:
            log.error("Could not save settings to %s: %s", self.path, exc)
            return False


def setup_logging(level: int = logging.INFO) -> None:
    """Attach a rotating log file. Never raises - logging is best effort."""
    try:
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = log_path()
        handler = logging.handlers.RotatingFileHandler(
            target, maxBytes=512 * 1024, backupCount=2, encoding="utf-8", delay=True
        )
    except OSError:
        # Read-only profile: fall back to the temp folder, then give up silently.
        try:
            target = Path(tempfile.gettempdir()) / APP_NAME / "snagcopy.log"
            target.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                target, maxBytes=512 * 1024, backupCount=2, encoding="utf-8", delay=True
            )
        except OSError:
            return
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
