"""SnagCopy application: wires hotkey, overlay, OCR, clipboard, tray and toasts.

Threading model
---------------
* The **main thread** owns every Tk widget (root, overlay, notifications,
  settings dialog) and runs the Tk event loop.
* The **hotkey thread** runs a Win32 message loop for ``WM_HOTKEY``.
* The **tray thread** runs pystray's icon loop.
* A short-lived **OCR thread** is started for each extraction.

Every background thread talks to the main thread exclusively through
``SnagCopyApp.post`` - a thread-safe queue drained by ``_pump``.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Any, Callable, Dict, Optional, Tuple

from PIL import Image

from . import APP_NAME, __version__, capture, clipboard, config, diagnostics, ocr, winapi
from .config import Config
from .hotkey import GlobalHotkey, format_hotkey, normalize_hotkey
from .history import HistoryStore
from .history_ui import HistoryDialog
from .notify import Notifier
from .overlay import SelectionOverlay
from .settings_ui import SettingsDialog
from .tray import TrayIcon

log = logging.getLogger(__name__)


def _short(text: str, limit: int = 170) -> str:
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


class SnagCopyApp:
    """The running SnagCopy application (no main window; tray only)."""

    PUMP_MS = 40
    WATCHDOG_MS = 500
    OVERLAY_TIMEOUT_S = 180.0
    OCR_TIMEOUT_S = 20.0

    def __init__(self) -> None:
        self._queue: "queue.Queue[Tuple[Callable[..., Any], Tuple[Any, ...]]]" = queue.Queue()
        self._closing = False
        self._busy = False
        self._phase = "idle"
        self._generation = 0
        self._phase_started = 0.0
        self._extract_started = 0.0
        self._meta: Dict[str, Any] = {}
        self._overlay: Optional[SelectionOverlay] = None
        self._settings: Optional[SettingsDialog] = None
        self._history_ui: Optional[HistoryDialog] = None
        self._hotkey: Optional[GlobalHotkey] = None
        self._tray: Optional[TrayIcon] = None
        self._prev_foreground = 0
        self._anchor: Optional[Tuple[int, int]] = None

        self.cfg = Config()
        self._history = HistoryStore()
        log.info("SnagCopy %s starting with settings %s", __version__, self.cfg.snapshot())

        winapi.enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_NAME)
        self.root.report_callback_exception = self._report_tk_error
        self.notifier = Notifier(self.root)

    # ------------------------------------------------------------------
    # Thread plumbing
    # ------------------------------------------------------------------
    def post(self, function: Callable[..., Any], *args: Any) -> None:
        """Schedule ``function(*args)`` on the Tk main thread (thread-safe)."""
        self._queue.put((function, args))

    def _pump(self) -> None:
        """Run functions posted by background threads; reschedules itself."""
        while not self._closing:
            try:
                function, args = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                function(*args)
            except Exception:
                log.exception("Error while handling a background event")
        if not self._closing:
            try:
                self.root.after(self.PUMP_MS, self._pump)
            except tk.TclError:
                pass

    @staticmethod
    def _report_tk_error(exc_type, exc_value, exc_tb) -> None:
        # Never let Tk pop up its own error dialog (there is no console).
        log.error("Unhandled Tk callback error", exc_info=(exc_type, exc_value, exc_tb))

    # ------------------------------------------------------------------
    # Startup / shutdown
    # ------------------------------------------------------------------
    def run(self) -> None:
        ok, error = self._register_hotkey(self.cfg["hotkey"])
        if not ok:
            self._announce_hotkey_failure(error)

        # Take the one-off mss/DC initialisation hit during startup instead
        # of on the user's first hotkey press.
        capture.warm_up()

        self._tray = TrayIcon(
            format_hotkey(self.cfg["hotkey"]),
            on_extract=lambda: self.post(self.request_extract),
            on_history=lambda: self.post(self.open_history),
            on_settings=lambda: self.post(self.open_settings),
            on_exit=lambda: self.post(self.shutdown),
        )
        self._tray.start()

        self.root.after(self.PUMP_MS, self._pump)
        self.root.after(self.WATCHDOG_MS, self._watchdog)
        log.info("SnagCopy ready")
        self.root.mainloop()

    # ------------------------------------------------------------------
    # Watchdog: recover if a selection or OCR job gets stuck
    # ------------------------------------------------------------------
    def _watchdog(self) -> None:
        if self._closing:
            return
        try:
            if self._busy:
                elapsed = time.monotonic() - self._phase_started
                if self._phase == "overlay":
                    overlay = self._overlay
                    if overlay is None or overlay.is_abandoned():
                        self._recover_stuck(
                            "The selection overlay closed unexpectedly, so SnagCopy reset itself."
                        )
                    elif not overlay.is_finishing() and elapsed > self.OVERLAY_TIMEOUT_S:
                        self._abort_extraction(
                            "Selection timed out",
                            "The selection overlay was open for too long and was closed. "
                            "Press the shortcut to try again.",
                        )
                elif self._phase == "ocr":
                    if elapsed > self.OCR_TIMEOUT_S:
                        self._abort_extraction(
                            "Text extraction timed out",
                            f"Text recognition did not finish within {self.OCR_TIMEOUT_S:g} "
                            "seconds. SnagCopy is ready again; please try a smaller selection.",
                        )
                elif self._phase == "capture":
                    if elapsed > 10.0:
                        self._recover_stuck(
                            "Screen capture did not finish in time, so SnagCopy reset itself."
                        )
        except Exception:
            log.exception("Watchdog check failed; resetting busy state")
            try:
                self._recover_stuck("SnagCopy recovered from an unexpected error.")
            except Exception:
                log.exception("Watchdog recovery failed")
        if not self._closing:
            try:
                self.root.after(self.WATCHDOG_MS, self._watchdog)
            except tk.TclError:
                pass

    def _abort_extraction(self, title: str, detail: str) -> None:
        """Cancel the current overlay / ignore the current OCR result."""
        overlay = self._overlay
        self._overlay = None
        # Invalidate the generation first so callbacks caused by cancel() are
        # ignored as stale.
        self._generation += 1
        was_busy = self._busy
        self._reset_busy_state()
        if overlay is not None:
            try:
                overlay.cancel()
            except Exception:
                log.debug("Overlay cancel during recovery failed", exc_info=True)
        if was_busy:
            log.warning("Extraction aborted: %s", title)
            self._restore_foreground()
            self._notify(title, detail, "warning", 4.5)

    def _recover_stuck(self, detail: str) -> None:
        self._abort_extraction("SnagCopy recovered", detail)

    def _reset_busy_state(self) -> None:
        self._busy = False
        self._phase = "idle"
        self._phase_started = 0.0
        self._extract_started = 0.0
        self._meta = {}

    def _finish_extraction(self, token: int) -> bool:
        """Clear the busy flag for ``token``; stale tokens return False."""
        if token != self._generation or not self._busy:
            return False
        self._reset_busy_state()
        return True

    def shutdown(self) -> None:
        if self._closing:
            return
        self._closing = True
        log.info("Shutting down")
        if self._overlay is not None:
            try:
                self._overlay.cancel()
            except Exception:
                log.debug("Overlay cancel failed", exc_info=True)
            self._overlay = None
        if self._settings is not None:
            try:
                self._settings.close()
            except Exception:
                log.debug("Settings close failed", exc_info=True)
            self._settings = None
        if self._history_ui is not None:
            try:
                self._history_ui.close()
            except Exception:
                log.debug("History close failed", exc_info=True)
            self._history_ui = None
        if self._hotkey is not None:
            self._hotkey.stop()
            self._hotkey = None
        if self._tray is not None:
            self._tray.stop()
            self._tray = None
        try:
            self.notifier.hide()
        except Exception:
            pass
        try:
            self.root.quit()
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        log.info("SnagCopy stopped")

    # ------------------------------------------------------------------
    # Hotkey management
    # ------------------------------------------------------------------
    def _make_hotkey(self, combo: str) -> GlobalHotkey:
        return GlobalHotkey(combo, callback=lambda: self.post(self.request_extract))

    def _register_hotkey(self, combo: str) -> Tuple[bool, str]:
        if self._hotkey is not None:
            self._hotkey.stop()
            self._hotkey = None
        candidate = self._make_hotkey(combo)
        if candidate.start():
            self._hotkey = candidate
            return True, ""
        log.warning("Could not register hotkey %s: %s", combo, candidate.error)
        return False, candidate.error or "Windows rejected the shortcut."

    def _announce_hotkey_failure(self, error: str) -> None:
        # Always shown (even if normal notifications are disabled): without a
        # working hotkey the user needs to know how to fix it.
        self.notifier.show(
            "Shortcut unavailable",
            f"{error} Open Settings from the tray icon to choose another shortcut.",
            kind="warning",
            duration=7.0,
        )

    def _swap_hotkey(self, old_combo: str, new_combo: str) -> Tuple[bool, str]:
        if self._hotkey is not None:
            self._hotkey.stop()
            self._hotkey = None
        candidate = self._make_hotkey(new_combo)
        if candidate.start():
            self._hotkey = candidate
            return True, ""
        error = candidate.error or "Windows rejected the shortcut."
        # Put the previous shortcut back so hotkey support keeps working.
        restore = self._make_hotkey(old_combo)
        if restore.start():
            self._hotkey = restore
            return False, (
                f"{format_hotkey(new_combo)} could not be registered: {error}\n"
                f"Your previous shortcut ({format_hotkey(old_combo)}) is still active."
            )
        self._hotkey = None
        log.error("Could not restore previous hotkey %s: %s", old_combo, restore.error)
        return False, (
            f"{format_hotkey(new_combo)} could not be registered: {error}\n"
            f"The previous shortcut ({format_hotkey(old_combo)}) could not be restored either; "
            "restart SnagCopy or pick another shortcut."
        )

    # ------------------------------------------------------------------
    # Extraction flow
    # ------------------------------------------------------------------
    def request_extract(self) -> None:
        if self._closing:
            return
        if self._settings is not None and self._settings.is_open():
            self._settings.lift()
            return
        if self._busy:
            log.info("Ignoring extraction request: one is already in progress (%s)", self._phase)
            return

        self._generation += 1
        token = self._generation
        self._busy = True
        self._phase = "capture"
        self._phase_started = time.monotonic()
        self._extract_started = time.perf_counter()
        self._meta = {"started": self._extract_started}
        self._anchor = None
        self._prev_foreground = winapi.get_foreground_window()
        try:
            rect = winapi.virtual_screen_rect()
            image, capture_ms = capture.grab_with_timing(rect)
        except Exception as exc:
            log.exception("Screen capture failed")
            self._finish_extraction(token)
            self._restore_foreground()
            self._notify("Screen capture failed", _short(exc), "error", 4.5)
            return

        meta = self._meta
        meta["capture_ms"] = capture_ms
        log.info(
            "Captured %dx%d region at (%d, %d) in %.1f ms",
            rect[2], rect[3], rect[0], rect[1], capture_ms,
        )

        overlay_started = time.perf_counter()
        try:
            self._overlay = SelectionOverlay(
                self.root,
                image,
                rect,
                on_done=lambda box: self._on_selection(token, image, rect, box, meta),
            )
        except Exception as exc:
            log.exception("Could not create the selection overlay")
            self._overlay = None
            self._finish_extraction(token)
            self._restore_foreground()
            self._notify("Could not start selection", _short(exc), "error", 4.5)
            return
        overlay_done = time.perf_counter()
        meta["overlay_ms"] = (overlay_done - overlay_started) * 1000.0
        meta["overlay_ready_at"] = overlay_done
        self._phase = "overlay"
        self._phase_started = time.monotonic()
        log.info("Selection overlay opened in %.1f ms", meta["overlay_ms"])

    def _on_selection(
        self,
        token: int,
        image: Image.Image,
        rect: Tuple[int, int, int, int],
        box,
        meta: Dict[str, Any],
    ) -> None:
        if token != self._generation or not self._busy:
            log.info("Ignoring selection from an expired extraction")
            return
        self._overlay = None
        if box is None:
            log.info("Selection cancelled by user")
            self._finish_extraction(token)
            self._restore_foreground()
            return

        try:
            left, top, right, bottom = box
            self._anchor = (rect[0] + (left + right) // 2, rect[1] + (top + bottom) // 2)
            crop = image.crop(box)
            log.info(
                "Selected %dx%d pixels at screen (%d, %d)",
                right - left, bottom - top, rect[0] + left, rect[1] + top,
            )
            # Give keyboard focus back to the user's application right away so they
            # can keep working while OCR runs, and paste as soon as it finishes.
            self._restore_foreground()
            settings = self.cfg.snapshot()
            meta["ocr_enqueued_at"] = time.perf_counter()
            self._phase = "ocr"
            self._phase_started = time.monotonic()
            threading.Thread(
                target=self._ocr_worker,
                args=(token, crop, settings, meta),
                name="SnagCopyOcr",
                daemon=True,
            ).start()
        except Exception as exc:
            log.exception("Could not start OCR")
            self._finish_extraction(token)
            self._notify("Text extraction failed", _short(exc), "error", 4.5)

    def _ocr_worker(
        self,
        token: int,
        crop: Image.Image,
        settings: Dict[str, Any],
        meta: Dict[str, Any],
    ) -> None:
        started = time.perf_counter()
        try:
            result = ocr.extract_text(crop, settings)
            elapsed = time.perf_counter() - started
            log.info(
                "OCR finished in %.0f ms using %s (%d characters, attempts=%d)",
                elapsed * 1000.0, result.engine, len(result.text), result.attempts,
            )
            self.post(self._on_ocr_done, token, result, elapsed, None, meta, started)
        except Exception as exc:
            elapsed = time.perf_counter() - started
            log.exception("OCR failed after %.0f ms", elapsed * 1000.0)
            self.post(
                self._on_ocr_done, token, None, elapsed,
                str(exc) or exc.__class__.__name__, meta, started,
            )

    def _log_timing(
        self,
        meta: Dict[str, Any],
        result: Optional[ocr.OcrResult],
        worker_started: float,
        done_at: float,
        clipboard_ms: Optional[float],
    ) -> float:
        """Log the stage timings of one extraction; returns active time in ms."""
        capture_ms = float(meta.get("capture_ms", 0.0))
        overlay_ms = float(meta.get("overlay_ms", 0.0))
        enqueued_at = float(meta.get("ocr_enqueued_at", done_at))
        ready_at = float(meta.get("overlay_ready_at", enqueued_at))
        ocr_wait_ms = max(0.0, (worker_started - enqueued_at) * 1000.0)
        ocr_wall_ms = max(0.0, (done_at - enqueued_at) * 1000.0)
        drag_ms = max(0.0, (enqueued_at - ready_at) * 1000.0)
        prepare_ms = result.prepare_ms if result is not None else 0.0
        recognise_ms = result.recognize_ms if result is not None else 0.0
        attempts = result.attempts if result is not None else 0
        chars = len(result.text) if result is not None else 0
        clip_value = f"{clipboard_ms:.1f} ms" if clipboard_ms is not None else "n/a"
        active_ms = capture_ms + overlay_ms + ocr_wall_ms + (clipboard_ms or 0.0)
        log.info(
            "Timing: capture=%.1f ms overlay=%.1f ms ocr_prepare=%.1f ms "
            "ocr_recognise=%.1f ms clipboard=%s total=%.1f ms "
            "(active; drag=%.0f ms, ocr_wait=%.1f ms, attempts=%d, chars=%d)",
            capture_ms, overlay_ms, prepare_ms, recognise_ms, clip_value,
            active_ms, drag_ms, ocr_wait_ms, attempts, chars,
        )
        return active_ms

    def _on_ocr_done(
        self,
        token: int,
        result: Optional[ocr.OcrResult],
        elapsed: float,
        error: Optional[str],
        meta: Dict[str, Any],
        worker_started: float,
    ) -> None:
        done_at = time.perf_counter()
        if token != self._generation or not self._busy or self._phase != "ocr":
            # The watchdog already timed this job out (or a new extraction has
            # started since). Never let a late result touch the UI or clipboard.
            log.info("Ignoring late OCR result for an expired extraction")
            return
        self._finish_extraction(token)

        if error is not None or result is None:
            self._log_timing(meta, result, worker_started, done_at, None)
            self._notify("Text extraction failed", _short(error or "Unknown error"), "error", 4.5)
            return

        text = result.text
        if not text or not text.strip():
            self._log_timing(meta, result, worker_started, done_at, 0.0)
            self._notify(
                "No text detected",
                "Try selecting a tighter region around the text, or enlarge the text.",
                "warning",
                3.0,
            )
            return

        copy_started = time.perf_counter()
        copied, clipboard_error = clipboard.copy_text(text)
        clipboard_ms = (time.perf_counter() - copy_started) * 1000.0
        active_ms = self._log_timing(meta, result, worker_started, done_at, clipboard_ms)

        if self.cfg["history_enabled"]:
            try:
                self._history.add(text, result.engine, active_ms)
                if self._history_ui is not None and self._history_ui.is_open():
                    self._history_ui.refresh()
            except Exception:
                log.exception("Could not record extraction in local history")

        lines = text.count("\n") + 1
        summary = (
            f"{len(text)} characters \u00b7 {lines} line{'s' if lines != 1 else ''} "
            f"\u00b7 {result.engine} \u00b7 {active_ms:.0f} ms"
        )
        if copied:
            self._notify("Text copied!", summary, "success")
        else:
            self._notify("Could not copy to clipboard", _short(clipboard_error), "error", 4.5)

    def _restore_foreground(self) -> None:
        previous, self._prev_foreground = self._prev_foreground, 0
        if previous:
            winapi.restore_foreground(previous)

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------
    def _notify(
        self,
        title: str,
        detail: str = "",
        kind: str = "info",
        duration: Optional[float] = None,
    ) -> None:
        if not self.cfg["show_notification"]:
            return
        if duration is None:
            try:
                duration = float(self.cfg["notification_seconds"])
            except (TypeError, ValueError):
                duration = 2.2
        self.notifier.show(title, detail, kind=kind, duration=duration, anchor=self._anchor)

    # ------------------------------------------------------------------
    # Capture history
    # ------------------------------------------------------------------
    def open_history(self) -> None:
        if self._closing or self._busy:
            return
        if self._settings is not None and self._settings.is_open():
            self._settings.lift()
            return
        if self._history_ui is not None and self._history_ui.is_open():
            self._history_ui.lift()
            return
        try:
            self._history_ui = HistoryDialog(
                self.root,
                self._history,
                enabled=bool(self.cfg["history_enabled"]),
                on_toggle=self._set_history_enabled,
                on_closed=self._on_history_closed,
            )
        except Exception as exc:
            log.exception("Could not open the history window")
            self._history_ui = None
            self._notify("Could not open History", _short(exc), "error", 4.5)

    def _on_history_closed(self) -> None:
        self._history_ui = None

    def _set_history_enabled(self, enabled: bool) -> Tuple[bool, str]:
        self.cfg["history_enabled"] = bool(enabled)
        saved = self.cfg.save()
        log.info(
            "Capture history %s%s",
            "enabled" if enabled else "disabled",
            "" if saved else " for this session only (settings file is not writable)",
        )
        return True, ""

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def open_settings(self) -> None:
        if self._closing or self._busy:
            return
        if self._settings is not None and self._settings.is_open():
            self._settings.lift()
            return
        if self._history_ui is not None and self._history_ui.is_open():
            self._history_ui.close()
        try:
            self._settings = SettingsDialog(
                self.root,
                self.cfg.snapshot(),
                on_save=self._apply_settings,
                on_closed=self._on_settings_closed,
            )
        except Exception as exc:
            log.exception("Could not open the settings dialog")
            self._settings = None
            self._notify("Could not open Settings", _short(exc), "error", 4.5)

    def _on_settings_closed(self) -> None:
        self._settings = None

    def _apply_settings(self, new_values: Dict[str, Any]) -> Tuple[bool, str]:
        old = self.cfg.snapshot()
        values = dict(new_values)
        try:
            values["hotkey"] = normalize_hotkey(str(values.get("hotkey") or old["hotkey"]))
        except ValueError as exc:
            return False, f"The shortcut is not valid: {exc}"

        # 1. "Start with Windows" (MSIX startup task, or HKCU Run when unpackaged)
        previous_startup = winapi.is_startup_enabled()
        wanted_startup = bool(values.get("start_with_windows", False))
        startup_changed = wanted_startup != previous_startup
        if startup_changed:
            startup_ok, startup_error = winapi.configure_startup(wanted_startup)
            if not startup_ok:
                return False, startup_error

        # 2. Global hotkey
        new_hotkey = values["hotkey"]
        if new_hotkey != old["hotkey"]:
            ok, error = self._swap_hotkey(old["hotkey"], new_hotkey)
            if not ok:
                if startup_changed:
                    winapi.set_startup(previous_startup)
                return False, error

        # 3. Persist and refresh the tray menu
        self.cfg.update(values)
        saved = self.cfg.save()
        if self._tray is not None:
            self._tray.update_hotkey(format_hotkey(self.cfg["hotkey"]))
        log.info("Settings applied: %s", self.cfg.snapshot())

        if saved:
            self.root.after(
                180, lambda: self._notify("Settings saved", "The new settings are active.", "success", 1.8)
            )
        else:
            self.root.after(
                180,
                lambda: self._notify(
                    "Settings not saved",
                    "They are active for this session only: the settings file is not writable.",
                    "warning",
                    4.0,
                ),
            )
        return True, ""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _prepare_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    config.setup_logging()

    if "--version" in args:
        print(f"{APP_NAME} {__version__}")
        return 0

    if "--diagnose" in args:
        _prepare_stdout()
        try:
            settings = Config().snapshot()
            print(diagnostics.collect(settings))
        except Exception as exc:
            print(f"Diagnostics failed: {exc}")
            return 1
        return 0

    if not winapi.acquire_single_instance():
        winapi.message_box(
            "SnagCopy is already running.\n\nLook for its icon in the system tray "
            "next to the clock (click the ^ arrow if it is hidden).",
            APP_NAME,
            winapi.MB_OK | winapi.MB_ICONINFORMATION,
        )
        return 0

    try:
        app = SnagCopyApp()
    except Exception as exc:
        log.exception("SnagCopy could not start")
        winapi.message_box(
            f"SnagCopy could not start.\n\n{exc}\n\nSee the log for details:\n{config.log_path()}",
            APP_NAME,
            winapi.MB_OK | winapi.MB_ICONERROR,
        )
        return 1

    try:
        app.run()
    except Exception as exc:
        log.exception("SnagCopy stopped because of an unexpected error")
        try:
            app.shutdown()
        except Exception:
            pass
        winapi.message_box(
            f"SnagCopy stopped because of an unexpected error.\n\n{exc}\n\n"
            f"See the log for details:\n{config.log_path()}",
            APP_NAME,
            winapi.MB_OK | winapi.MB_ICONERROR,
        )
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
