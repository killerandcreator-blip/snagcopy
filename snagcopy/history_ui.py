"""Searchable local capture-history window for SnagCopy."""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Dict, List, Optional, Tuple

from . import clipboard, winapi
from .history import HistoryEntry, HistoryStore

log = logging.getLogger(__name__)

HINT_COLOR = "#4b5563"


class HistoryDialog:
    """Non-modal window listing the last 20 extractions stored on this PC.

    ``on_toggle(enabled)`` returns ``(ok, error_message)`` so the off switch
    can persist the setting and the checkbox can revert if saving fails.
    """

    def __init__(
        self,
        root: tk.Tk,
        store: HistoryStore,
        enabled: bool,
        on_toggle: Callable[[bool], Tuple[bool, str]],
        on_closed: Optional[Callable[[], None]] = None,
    ) -> None:
        self._store = store
        self._enabled = bool(enabled)
        self._on_toggle = on_toggle
        self._on_closed = on_closed
        self._closed = False
        self._ready = False
        self._shown: Dict[str, HistoryEntry] = {}
        self._selected_text: Optional[str] = None

        self.win = tk.Toplevel(root)
        self.win.title("SnagCopy History")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda event: self.close())
        self.win.geometry(self._initial_geometry(root))
        self.win.minsize(620, 420)

        self.search_var = tk.StringVar(value="")
        self.enabled_var = tk.BooleanVar(value=self._enabled)

        self._build_widgets()
        self._center(root)
        self._ready = True
        self.refresh()

        self.win.deiconify()
        self.win.lift()
        try:
            self.win.focus_force()
        except tk.TclError:
            pass

    # -- geometry / construction ------------------------------------------
    @staticmethod
    def _initial_geometry(root: tk.Tk) -> str:
        return "780x580"

    def _center(self, root: tk.Tk) -> None:
        self.win.update_idletasks()
        width = 780
        height = 580
        try:
            screen_w = root.winfo_screenwidth()
            screen_h = root.winfo_screenheight()
        except tk.TclError:
            screen_w, screen_h = 1280, 800
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.win.geometry(f"{width}x{height}+{x}+{y}")

    def _build_widgets(self) -> None:
        style = ttk.Style(self.win)
        if "vista" in style.theme_names():
            try:
                style.theme_use("vista")
            except tk.TclError:
                pass

        outer = ttk.Frame(self.win, padding=12)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(3, weight=1)

        # Search row
        search_row = ttk.Frame(outer)
        search_row.grid(row=0, column=0, sticky="ew")
        search_row.columnconfigure(1, weight=1)
        ttk.Label(search_row, text="Search:").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=1, sticky="ew")
        self.search_var.trace_add("write", self._on_search_changed)
        ttk.Button(
            search_row, text="Clear search", command=lambda: self.search_var.set(""), width=12
        ).grid(row=0, column=2, sticky="w", padx=(8, 0))

        # Off switch and privacy note
        options_row = ttk.Frame(outer)
        options_row.grid(row=1, column=0, sticky="ew", pady=(10, 4))
        options_row.columnconfigure(1, weight=1)
        self.enabled_check = ttk.Checkbutton(
            options_row,
            text="Save capture history on this PC",
            variable=self.enabled_var,
            command=self._toggle_enabled,
        )
        self.enabled_check.grid(row=0, column=0, sticky="w")
        ttk.Label(
            options_row,
            text="Last 20 extractions \u00b7 stored only on this PC \u00b7 never uploaded",
            foreground=HINT_COLOR,
        ).grid(row=0, column=1, sticky="e")

        self.status_var = tk.StringVar(value="")
        ttk.Label(outer, textvariable=self.status_var, foreground=HINT_COLOR).grid(
            row=2, column=0, sticky="w", pady=(0, 6)
        )

        # List
        list_frame = ttk.Frame(outer)
        list_frame.grid(row=3, column=0, sticky="nsew")
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        columns = ("when", "engine", "chars", "preview")
        self.tree = ttk.Treeview(
            list_frame, columns=columns, show="headings", selectmode="browse", height=8
        )
        self.tree.heading("when", text="When")
        self.tree.heading("engine", text="Engine")
        self.tree.heading("chars", text="Characters")
        self.tree.heading("preview", text="Text")
        self.tree.column("when", width=150, minwidth=130, stretch=False, anchor="w")
        self.tree.column("engine", width=140, minwidth=100, stretch=False, anchor="w")
        self.tree.column("chars", width=82, minwidth=70, stretch=False, anchor="e")
        self.tree.column("preview", width=360, minwidth=180, stretch=True, anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda event: self.copy_selected())

        # Full text of the selected extraction
        detail_frame = ttk.LabelFrame(outer, text="Selected extraction", padding=(8, 6))
        detail_frame.grid(row=4, column=0, sticky="nsew", pady=(10, 0))
        detail_frame.columnconfigure(0, weight=1)
        self.detail = tk.Text(
            detail_frame,
            height=8,
            wrap="word",
            relief="solid",
            borderwidth=1,
            font=("Segoe UI", 10),
            bg="#ffffff",
            fg="#111827",
            padx=8,
            pady=6,
            state="disabled",
        )
        self.detail.grid(row=0, column=0, sticky="nsew")
        detail_scroll = ttk.Scrollbar(detail_frame, orient="vertical", command=self.detail.yview)
        detail_scroll.grid(row=0, column=1, sticky="ns")
        self.detail.configure(yscrollcommand=detail_scroll.set)

        # Buttons
        buttons = ttk.Frame(outer)
        buttons.grid(row=5, column=0, sticky="ew", pady=(12, 0))
        ttk.Button(buttons, text="Close", command=self.close, width=12).pack(side="right")
        ttk.Button(
            buttons, text="Clear history", command=self._clear, width=14
        ).pack(side="right", padx=(0, 8))
        self.copy_button = ttk.Button(
            buttons, text="Copy selected", command=self.copy_selected, width=15
        )
        self.copy_button.pack(side="left")

    # -- public API --------------------------------------------------------
    def is_open(self) -> bool:
        if self._closed:
            return False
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

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self._on_closed is not None:
            try:
                self._on_closed()
            except Exception:
                log.exception("History closed callback failed")

    # -- list / detail -----------------------------------------------------
    def _on_search_changed(self, *_args) -> None:
        if self._ready:
            self.refresh()

    def _status_text(self, shown: int, total: int) -> str:
        state = (
            "History is on: new extractions are saved on this PC."
            if self._enabled
            else "History is off: new extractions are not saved. Existing entries stay until you clear them."
        )
        if total == 0:
            return state + "  No saved extractions."
        query = self.search_var.get().strip()
        if query:
            return f"{state}  {shown} of {total} saved extraction{'s' if total != 1 else ''} match."
        return f"{state}  {total} of {self._store.limit} saved."

    def refresh(self) -> None:
        """Reload the list from the store, applying the current search text."""
        if self._closed:
            return
        try:
            query = self.search_var.get()
            entries: List[HistoryEntry] = self._store.search(query)
            total = len(self._store)
            selected = self._current_entry()
            previous_text = selected.text if selected is not None else self._selected_text

            for iid in self.tree.get_children():
                self.tree.delete(iid)
            self._shown = {}
            for index, entry in enumerate(entries):
                iid = f"entry-{index}"
                self._shown[iid] = entry
                self.tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(entry.when, entry.engine, str(len(entry.text)), entry.preview),
                )

            # Keep a selection when possible (after copying, clearing, toggling
            # or refreshing after a new extraction).
            reselect = None
            if previous_text is not None:
                for iid, entry in self._shown.items():
                    if entry.text == previous_text:
                        reselect = iid
                        break
            if reselect is None and entries:
                reselect = self.tree.get_children()[0]
            if reselect is not None:
                self.tree.selection_set(reselect)
                self.tree.focus(reselect)
                self.tree.see(reselect)
            self.status_var.set(self._status_text(len(entries), total))
            self._show_detail(self._shown.get(reselect) if reselect else None)
            self._update_copy_button()
        except tk.TclError:
            pass

    def _current_entry(self) -> Optional[HistoryEntry]:
        selection = self.tree.selection()
        if not selection:
            return None
        return self._shown.get(selection[0])

    def _on_select(self, _event=None) -> None:
        entry = self._current_entry()
        if entry is not None:
            self._selected_text = entry.text
        self._show_detail(entry)

    def _show_detail(self, entry: Optional[HistoryEntry]) -> None:
        try:
            self.detail.configure(state="normal")
            self.detail.delete("1.0", "end")
            if entry is not None:
                lines = entry.lines
                header = (
                    f"{entry.when}  \u00b7  {entry.engine}  \u00b7  {len(entry.text)} characters"
                    f"  \u00b7  {lines} line{'s' if lines != 1 else ''}"
                )
                self.detail.insert("1.0", header + "\n\n" + entry.text)
            self.detail.configure(state="disabled")
        except tk.TclError:
            pass
        self._update_copy_button()

    def _update_copy_button(self) -> None:
        try:
            self.copy_button.configure(state="normal" if self._current_entry() is not None else "disabled")
        except (tk.TclError, AttributeError):
            pass

    # -- actions -----------------------------------------------------------
    def copy_selected(self) -> bool:
        entry = self._current_entry()
        if entry is None:
            return False
        ok, error = clipboard.copy_text(entry.text)
        if ok:
            self._selected_text = entry.text
            self.status_var.set(
                f"Copied {len(entry.text)} characters from history to the clipboard."
            )
        else:
            self.status_var.set(f"Could not copy: {error}")
        return ok

    def _toggle_enabled(self) -> None:
        wanted = bool(self.enabled_var.get())
        try:
            ok, error = self._on_toggle(wanted)
        except Exception as exc:
            log.exception("History toggle failed")
            ok, error = False, str(exc) or exc.__class__.__name__
        if not ok:
            self.enabled_var.set(not wanted)
            messagebox.showerror("SnagCopy", error or "The history setting could not be changed.", parent=self.win)
            return
        self._enabled = wanted
        self.refresh()

    def _clear(self, confirm: bool = True) -> bool:
        if len(self._store) == 0:
            self.refresh()
            return True
        if confirm:
            answer = messagebox.askyesno(
                "Clear history",
                "Delete all saved extractions from this PC?\n\nThis cannot be undone.",
                parent=self.win,
            )
            if not answer:
                return False
        self._selected_text = None
        ok = self._store.clear()
        try:
            self.tree.selection_remove(self.tree.selection())
        except tk.TclError:
            pass
        self.refresh()
        if not ok:
            messagebox.showwarning(
                "SnagCopy",
                "Some history data could not be deleted. Close any program using the file and try again.",
                parent=self.win,
            )
        else:
            self.status_var.set(
                ("History is on: new extractions are saved on this PC." if self._enabled
                 else "History is off: new extractions are not saved.")
                + "  History cleared."
            )
        return ok
