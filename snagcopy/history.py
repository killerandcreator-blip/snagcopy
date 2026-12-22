"""Local capture history for SnagCopy.

The last :data:`HISTORY_LIMIT` non-empty text extractions are kept in
``%APPDATA%\\SnagCopy\\history.json`` (or ``SNAGCOPY_DATA_DIR`` when set).
Nothing is uploaded, synced or logged: history stays on this PC, and no
screenshots are ever stored. Users can turn recording off in Settings or the
History window and erase everything with the Clear history button.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config

log = logging.getLogger(__name__)

HISTORY_LIMIT = 20
HISTORY_VERSION = 1


def format_timestamp(timestamp: float) -> str:
    """Local date and time for display in the History window."""
    try:
        return datetime.fromtimestamp(float(timestamp)).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return ""


@dataclass
class HistoryEntry:
    timestamp: float
    engine: str
    elapsed_ms: float
    text: str

    @property
    def lines(self) -> int:
        return self.text.count("\n") + 1

    @property
    def when(self) -> str:
        return format_timestamp(self.timestamp)

    @property
    def preview(self) -> str:
        """Single-line preview for the list (the full text is shown below it)."""
        one_line = " ".join(self.text.split())
        if len(one_line) > 110:
            return one_line[:109].rstrip() + "\u2026"
        return one_line

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "engine": self.engine,
            "elapsed_ms": self.elapsed_ms,
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> Optional["HistoryEntry"]:
        if not isinstance(raw, dict):
            return None
        text = raw.get("text")
        if not isinstance(text, str) or not text.strip():
            return None
        try:
            timestamp = float(raw.get("timestamp", 0.0))
        except (TypeError, ValueError):
            timestamp = 0.0
        try:
            elapsed_ms = float(raw.get("elapsed_ms", 0.0))
        except (TypeError, ValueError):
            elapsed_ms = 0.0
        engine = raw.get("engine")
        engine = str(engine).strip() if engine is not None else ""
        return cls(
            timestamp=timestamp if timestamp > 0 else 0.0,
            engine=engine or "Unknown engine",
            elapsed_ms=max(0.0, elapsed_ms),
            text=text,
        )


class HistoryStore:
    """Bounded, atomically saved list of recent extractions (newest first)."""

    def __init__(self, path: Optional[Path] = None, limit: int = HISTORY_LIMIT) -> None:
        self.path = Path(path) if path is not None else config.history_path()
        self.limit = max(1, int(limit))
        self._lock = threading.RLock()
        self._items: List[HistoryEntry] = []
        self.load()

    # -- reading ---------------------------------------------------------
    def load(self) -> None:
        with self._lock:
            self._items = []
            try:
                if not self.path.exists():
                    return
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return
            except (OSError, ValueError) as exc:
                log.warning("Could not read capture history from %s: %s", self.path, exc)
                return
            records = raw.get("items") if isinstance(raw, dict) else None
            if not isinstance(records, list):
                log.warning("Capture history file %s has an unexpected format; ignoring it", self.path)
                return
            for record in records:
                entry = HistoryEntry.from_dict(record)
                if entry is not None:
                    self._items.append(entry)
                if len(self._items) >= self.limit:
                    break

    def items(self) -> List[HistoryEntry]:
        with self._lock:
            return list(self._items)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    def search(self, query: str = "") -> List[HistoryEntry]:
        """Case-insensitive substring search over text, engine and timestamp."""
        needle = (query or "").strip().lower()
        with self._lock:
            entries = list(self._items)
        if not needle:
            return entries
        matches: List[HistoryEntry] = []
        for entry in entries:
            haystacks = (entry.text.lower(), entry.engine.lower(), entry.when.lower())
            if any(needle in value for value in haystacks):
                matches.append(entry)
        return matches

    # -- writing ---------------------------------------------------------
    def add(
        self,
        text: str,
        engine: str,
        elapsed_ms: float,
        timestamp: Optional[float] = None,
    ) -> Optional[HistoryEntry]:
        """Store one extraction (newest first, oldest beyond the limit dropped)."""
        if not isinstance(text, str) or not text.strip():
            return None
        try:
            elapsed = max(0.0, float(elapsed_ms))
        except (TypeError, ValueError):
            elapsed = 0.0
        entry = HistoryEntry(
            timestamp=float(timestamp) if timestamp is not None else time.time(),
            engine=str(engine or "Unknown engine"),
            elapsed_ms=elapsed,
            text=text,
        )
        with self._lock:
            self._items.insert(0, entry)
            del self._items[self.limit:]
            self._save_locked()
            count = len(self._items)
        # Never log the recognized text itself.
        log.info("Saved extraction to local history (%d chars, %d/%d entries)", len(text), count, self.limit)
        return entry

    def _save_locked(self) -> bool:
        payload = {
            "version": HISTORY_VERSION,
            "items": [entry.to_dict() for entry in self._items],
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_name(self.path.name + ".tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, self.path)
            return True
        except OSError as exc:
            log.error("Could not save capture history to %s: %s", self.path, exc)
            return False

    def clear(self) -> bool:
        """Delete every saved extraction from disk and memory."""
        with self._lock:
            self._items = []
            removed = True
            for target in (self.path, self.path.with_name(self.path.name + ".tmp")):
                try:
                    target.unlink()
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    removed = False
                    log.error("Could not delete capture history file %s: %s", target, exc)
        log.info("Capture history cleared")
        return removed
