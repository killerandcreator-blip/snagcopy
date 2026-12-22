"""Settings dialog for SnagCopy."""

from __future__ import annotations

import logging
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Dict, Optional, Tuple

from . import hotkey as hotkey_utils
from . import ocr, winapi

log = logging.getLogger(__name__)

ENGINE_KEYS = ("auto", "windows", "tesseract")
ENGINE_LABELS = ("Auto (recommended)", "Windows OCR (built in)", "Tesseract OCR")

# Index 0 means automatic upscaling; the remaining entries are manual factors.
UPSCALE_LABELS = ("Auto (recommended)", "1\u00d7 (off)", "1.5\u00d7", "2\u00d7", "3\u00d7", "4\u00d7")
UPSCALE_VALUES: Tuple[Optional[float], ...] = (None, 1.0, 1.5, 2.0, 3.0, 4.0)

HINT_COLOR = "#4b5563"


def _upscale_label(cfg: Dict[str, Any]) -> str:
    if cfg.get("auto_scale", True):
        return UPSCALE_LABELS[0]
    try:
        factor = float(cfg.get("scale_factor", 2.0))
    except (TypeError, ValueError):
        factor = 2.0
    # Snap to the nearest manual choice offered in the combobox.
    best_index = 1
    best_delta = None
    for index in range(1, len(UPSCALE_VALUES)):
        delta = abs(float(UPSCALE_VALUES[index]) - factor)
        if best_delta is None or delta < best_delta:
            best_delta, best_index = delta, index
    return UPSCALE_LABELS[best_index]


class SettingsDialog:
    """Modal settings window. ``on_save(new_values)`` returns ``(ok, error)``."""

    def __init__(
        self,
        root: tk.Tk,
        cfg: Dict[str, Any],
        on_save: Callable[[Dict[str, Any]], Tuple[bool, str]],
        on_closed: Optional[Callable[[], None]] = None,
    ) -> None:
        self._cfg = dict(cfg)
        self._on_save = on_save
        self._on_closed = on_closed
        self._recorder: Optional[hotkey_utils.HotkeyRecorder] = None
        self._record_dialog: Optional[tk.Toplevel] = None
        self._closed = False

        self.win = tk.Toplevel(root)
        self.win.title("SnagCopy Settings")
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self._close)
        self.win.bind("<Escape>", lambda event: self._close())
        self.win.bind("<Return>", lambda event: self._save())

        self._build_variables()
        self._build_widgets()
        self._center()

        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        try:
            self.win.grab_set()
        except tk.TclError:
            pass

    # -- public helpers --------------------------------------------------
    def is_open(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def lift(self) -> None:
        try:
            self.win.deiconify()
            self.win.lift()
            self.win.focus_force()
        except tk.TclError:
            pass

    # -- construction ----------------------------------------------------
    def _build_variables(self) -> None:
        cfg = self._cfg
        try:
            engine_index = ENGINE_KEYS.index(str(cfg.get("ocr_engine", "auto")))
        except ValueError:
            engine_index = 0
        self.engine_var = tk.StringVar(value=ENGINE_LABELS[engine_index])
        self.win_lang_var = tk.StringVar(value=str(cfg.get("windows_ocr_language", "")))
        self.tess_lang_var = tk.StringVar(value=str(cfg.get("tesseract_lang", "eng")))
        self.tess_cmd_var = tk.StringVar(value=str(cfg.get("tesseract_cmd", "")))
        self.upscale_var = tk.StringVar(value=_upscale_label(cfg))
        self.invert_var = tk.BooleanVar(value=bool(cfg.get("invert_dark", True)))
        self.trim_var = tk.BooleanVar(value=bool(cfg.get("trim_trailing_blank", True)))
        self.hotkey_var = tk.StringVar(value=hotkey_utils.format_hotkey(str(cfg.get("hotkey", ""))))
        self.notify_var = tk.BooleanVar(value=bool(cfg.get("show_notification", True)))
        try:
            duration = float(cfg.get("notification_seconds", 2.2))
        except (TypeError, ValueError):
            duration = 2.2
        self.duration_var = tk.StringVar(value=f"{duration:g}")
        self.startup_var = tk.BooleanVar(value=winapi.is_startup_enabled())
        self.history_var = tk.BooleanVar(value=bool(cfg.get("history_enabled", True)))

    def _build_widgets(self) -> None:
        style = ttk.Style(self.win)
        if "vista" in style.theme_names():
            try:
                style.theme_use("vista")
            except tk.TclError:
                pass

        outer = ttk.Frame(self.win, padding=14)
        outer.pack(fill="both", expand=True)

        # ---------------- OCR ----------------
        ocr_frame = ttk.LabelFrame(outer, text="Text recognition (OCR)", padding=(12, 8))
        ocr_frame.pack(fill="x")
        ocr_frame.columnconfigure(1, weight=1)

        ttk.Label(ocr_frame, text="Engine:").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Combobox(
            ocr_frame, textvariable=self.engine_var, values=ENGINE_LABELS,
            state="readonly", width=26,
        ).grid(row=0, column=1, columnspan=2, sticky="w", pady=3)

        ttk.Label(ocr_frame, text="Windows OCR language:").grid(row=1, column=0, sticky="w", pady=3)
        win_langs = ocr.available_windows_languages()
        ttk.Combobox(
            ocr_frame, textvariable=self.win_lang_var, values=win_langs, width=26,
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=3)
        ttk.Label(
            ocr_frame, text="Leave blank to use your Windows account languages.", foreground=HINT_COLOR,
        ).grid(row=2, column=1, columnspan=2, sticky="w")

        ttk.Label(ocr_frame, text="Tesseract language:").grid(row=3, column=0, sticky="w", pady=(8, 3))
        ttk.Entry(ocr_frame, textvariable=self.tess_lang_var, width=14).grid(
            row=3, column=1, columnspan=2, sticky="w", pady=(8, 3)
        )

        ttk.Label(ocr_frame, text="Tesseract program:").grid(row=4, column=0, sticky="w", pady=3)
        ttk.Entry(ocr_frame, textvariable=self.tess_cmd_var).grid(row=4, column=1, sticky="ew", pady=3)
        ttk.Button(ocr_frame, text="Browse\u2026", command=self._browse_tesseract, width=10).grid(
            row=4, column=2, sticky="w", padx=(8, 0), pady=3
        )

        ttk.Label(ocr_frame, text="Upscaling:").grid(row=5, column=0, sticky="w", pady=(8, 3))
        ttk.Combobox(
            ocr_frame, textvariable=self.upscale_var, values=UPSCALE_LABELS,
            state="readonly", width=26,
        ).grid(row=5, column=1, columnspan=2, sticky="w", pady=(8, 3))

        ttk.Checkbutton(
            ocr_frame, text="Invert dark captures (light text on a dark background)",
            variable=self.invert_var,
        ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(6, 1))
        ttk.Checkbutton(
            ocr_frame, text="Trim trailing blank lines from copied text", variable=self.trim_var,
        ).grid(row=7, column=0, columnspan=3, sticky="w", pady=1)

        # ---------------- Behaviour ----------------
        behaviour = ttk.LabelFrame(outer, text="Shortcut and behaviour", padding=(12, 8))
        behaviour.pack(fill="x", pady=(12, 0))
        behaviour.columnconfigure(1, weight=1)

        ttk.Label(behaviour, text="Global hotkey:").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(behaviour, textvariable=self.hotkey_var, width=24).grid(row=0, column=1, sticky="w", pady=3)
        ttk.Button(behaviour, text="Record\u2026", command=self._record_hotkey, width=10).grid(
            row=0, column=2, sticky="w", padx=(8, 0), pady=3
        )
        ttk.Label(
            behaviour,
            text="Click Record and press the new combination, or type it (for example Win+Shift+X).",
            foreground=HINT_COLOR,
        ).grid(row=1, column=1, columnspan=2, sticky="w")

        ttk.Checkbutton(
            behaviour, text="Show a notification after each capture", variable=self.notify_var,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 1))

        ttk.Label(behaviour, text="Notification time:").grid(row=3, column=0, sticky="w", pady=3)
        duration_box = ttk.Frame(behaviour)
        duration_box.grid(row=3, column=1, columnspan=2, sticky="w", pady=3)
        ttk.Spinbox(
            duration_box, textvariable=self.duration_var, from_=0.5, to=30.0, increment=0.5,
            width=7, format="%.1f",
        ).pack(side="left")
        ttk.Label(duration_box, text="seconds", foreground=HINT_COLOR).pack(side="left", padx=(6, 0))

        ttk.Checkbutton(
            behaviour, text="Start SnagCopy when I sign in to Windows", variable=self.startup_var,
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 1))
        ttk.Checkbutton(
            behaviour,
            text="Save capture history on this PC (last 20 extractions; never uploaded)",
            variable=self.history_var,
        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(2, 1))

        # ---------------- Diagnostics ----------------
        diag_frame = ttk.LabelFrame(outer, text="Diagnostics", padding=(12, 8))
        diag_frame.pack(fill="x", pady=(12, 0))
        diag_frame.columnconfigure(0, weight=1)

        self._diag_text = tk.Text(
            diag_frame, height=4, width=74, wrap="word", relief="solid", borderwidth=1,
            font=("Consolas", 9), bg="#ffffff", fg="#111827", padx=6, pady=4,
        )
        self._diag_text.grid(row=0, column=0, sticky="ew")
        self._diag_text.configure(state="disabled")
        ttk.Button(diag_frame, text="Check OCR engines", command=self._run_diagnostics).grid(
            row=1, column=0, sticky="w", pady=(6, 0)
        )

        # ---------------- Buttons ----------------
        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Label(
            buttons, text="Settings are saved when you click Save.", foreground=HINT_COLOR,
        ).pack(side="left")
        ttk.Button(buttons, text="Save", command=self._save, width=12).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self._close, width=12).pack(side="right", padx=(0, 8))

    def _center(self) -> None:
        self.win.update_idletasks()
        width = self.win.winfo_reqwidth()
        height = self.win.winfo_reqheight()
        screen_w = self.win.winfo_screenwidth()
        screen_h = self.win.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.win.geometry(f"+{x}+{y}")

    # -- actions ---------------------------------------------------------
    def _browse_tesseract(self) -> None:
        current = self.tess_cmd_var.get().strip()
        initial = None
        if current:
            initial = current.replace("/", "\\").rsplit("\\", 1)[0]
        try:
            filename = filedialog.askopenfilename(
                parent=self.win,
                title="Locate tesseract.exe",
                initialdir=initial or "C:\\Program Files\\Tesseract-OCR",
                filetypes=[("Tesseract executable", "tesseract.exe"), ("Programs", "*.exe"), ("All files", "*.*")],
            )
        except tk.TclError:
            return
        if filename:
            self.tess_cmd_var.set(filename)

    def _run_diagnostics(self) -> None:
        probe = dict(self._cfg)
        probe["tesseract_cmd"] = self.tess_cmd_var.get().strip()
        probe["tesseract_lang"] = self.tess_lang_var.get().strip() or "eng"
        probe["ocr_engine"] = self._selected_engine()
        try:
            report = ocr.diagnostics(probe)
        except Exception as exc:  # diagnostics must never crash the dialog
            report = f"Diagnostics failed: {exc}"
        self._diag_text.configure(state="normal")
        self._diag_text.delete("1.0", "end")
        self._diag_text.insert("1.0", report)
        self._diag_text.configure(state="disabled")

    def _selected_engine(self) -> str:
        try:
            return ENGINE_KEYS[ENGINE_LABELS.index(self.engine_var.get())]
        except ValueError:
            return "auto"

    def _record_hotkey(self) -> None:
        if self._recorder is not None:
            return
        dialog = tk.Toplevel(self.win)
        dialog.title("Record shortcut")
        dialog.resizable(False, False)
        dialog.transient(self.win)
        dialog.configure(padx=26, pady=18)
        tk.Label(dialog, text="Press the new shortcut now", font=("Segoe UI", 11, "bold")).pack()
        tk.Label(
            dialog, text="For example: Win + Shift + X\nPress Esc to cancel.", fg=HINT_COLOR,
        ).pack(pady=(6, 0))

        results: "queue.Queue[Tuple[Optional[str], str]]" = queue.Queue()
        recorder = hotkey_utils.HotkeyRecorder(lambda combo, error: results.put((combo, error)))
        self._recorder = recorder
        self._record_dialog = dialog

        dialog.protocol("WM_DELETE_WINDOW", lambda: self._stop_recording())
        dialog.bind("<Escape>", lambda event: self._stop_recording())

        dialog.update_idletasks()
        x = self.win.winfo_rootx() + (self.win.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.win.winfo_rooty() + (self.win.winfo_height() - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")
        dialog.deiconify()
        dialog.lift()
        dialog.focus_force()
        try:
            dialog.grab_set()
        except tk.TclError:
            pass
        recorder.start()
        dialog.after(30, lambda: self._poll_recording(results, dialog, recorder))

    def _poll_recording(self, results, dialog: tk.Toplevel, recorder: hotkey_utils.HotkeyRecorder) -> None:
        if self._recorder is not recorder:
            return
        try:
            combo, error = results.get_nowait()
        except queue.Empty:
            try:
                dialog.after(30, lambda: self._poll_recording(results, dialog, recorder))
            except tk.TclError:
                pass
            return
        self._recorder = None
        self._record_dialog = None
        self._destroy_record_dialog(dialog)
        if combo:
            self.hotkey_var.set(hotkey_utils.format_hotkey(combo))
        elif error:
            messagebox.showwarning("SnagCopy", error, parent=self.win)

    def _destroy_record_dialog(self, dialog: tk.Toplevel) -> None:
        try:
            dialog.grab_release()
        except tk.TclError:
            pass
        try:
            dialog.destroy()
        except tk.TclError:
            pass

    def _stop_recording(self) -> None:
        recorder, self._recorder = self._recorder, None
        dialog, self._record_dialog = self._record_dialog, None
        if recorder is not None:
            recorder.stop()
        if dialog is not None:
            self._destroy_record_dialog(dialog)

    def _save(self) -> None:
        if self._closed:
            return
        if self._recorder is not None:
            self._stop_recording()
        try:
            combo = hotkey_utils.normalize_hotkey(self.hotkey_var.get())
        except ValueError as exc:
            messagebox.showerror(
                "SnagCopy", f"The shortcut is not valid.\n\n{exc}", parent=self.win
            )
            return

        raw_duration = self.duration_var.get().strip().replace(",", ".")
        try:
            duration = float(raw_duration)
        except ValueError:
            duration = -1.0
        if not (0.5 <= duration <= 30.0):
            messagebox.showerror(
                "SnagCopy",
                "Notification time must be a number of seconds between 0.5 and 30.",
                parent=self.win,
            )
            return

        try:
            upscale_value = UPSCALE_VALUES[UPSCALE_LABELS.index(self.upscale_var.get())]
        except ValueError:
            upscale_value = None
        if upscale_value is None:
            auto_scale, scale_factor = True, 2.0
        else:
            auto_scale, scale_factor = False, float(upscale_value)

        new_values: Dict[str, Any] = {
            "hotkey": combo,
            "ocr_engine": self._selected_engine(),
            "windows_ocr_language": self.win_lang_var.get().strip(),
            "tesseract_lang": self.tess_lang_var.get().strip() or "eng",
            "tesseract_cmd": self.tess_cmd_var.get().strip().strip('"'),
            "auto_scale": auto_scale,
            "scale_factor": scale_factor,
            "invert_dark": bool(self.invert_var.get()),
            "trim_trailing_blank": bool(self.trim_var.get()),
            "show_notification": bool(self.notify_var.get()),
            "notification_seconds": round(duration, 2),
            "start_with_windows": bool(self.startup_var.get()),
            "history_enabled": bool(self.history_var.get()),
        }
        try:
            ok, error = self._on_save(new_values)
        except Exception as exc:
            log.exception("Applying settings failed")
            ok, error = False, f"Unexpected error: {exc}"
        if not ok:
            messagebox.showerror(
                "SnagCopy", error or "The settings could not be applied.", parent=self.win
            )
            return
        self._close()

    def close(self) -> None:
        """Public alias used by the application when shutting down."""
        self._close()

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop_recording()
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self._on_closed is not None:
            try:
                self._on_closed()
            except Exception:
                log.exception("Settings closed callback failed")
