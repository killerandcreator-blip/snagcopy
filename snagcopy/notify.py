"""Small, non-activating toast notifications for SnagCopy."""

from __future__ import annotations

import logging
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, Optional, Tuple

from . import winapi

log = logging.getLogger(__name__)

# The window itself is painted in this colour and made transparent per pixel,
# which is what gives the notification rounded corners.
_TRANSPARENT = "#010203"
_CARD_BG = "#111827"
_CARD_BORDER = "#273244"
_TITLE_FG = "#f9fafb"
_DETAIL_FG = "#9ca3af"

# kind -> (accent colour, glyph, glyph colour)
_KINDS = {
    "success": ("#22c55e", "\u2713", "#052e16"),
    "warning": ("#f59e0b", "!", "#1f1300"),
    "error": ("#ef4444", "!", "#ffffff"),
    "info": ("#3b82f6", "i", "#ffffff"),
}


def _rounded_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, radius: float, **kwargs):
    """Draw a rounded rectangle on a Tk canvas using a smoothed polygon."""
    points = [
        x1 + radius, y1,
        x2 - radius, y1,
        x2, y1,
        x2, y1 + radius,
        x2, y2 - radius,
        x2, y2,
        x2 - radius, y2,
        x1 + radius, y2,
        x1, y2,
        x1, y2 - radius,
        x1, y1 + radius,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def _elide(font: tkfont.Font, text: str, max_width: int) -> str:
    if font.measure(text) <= max_width:
        return text
    ellipsis = "\u2026"
    while text and font.measure(text + ellipsis) > max_width:
        text = text[:-1]
    return text.rstrip() + ellipsis


class Notifier:
    """Shows one toast at a time in the bottom-right corner of the active monitor."""

    MAX_TEXT_WIDTH = 430

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._win: Optional[tk.Toplevel] = None
        self._generation = 0

    # -- public API ------------------------------------------------------
    def show(
        self,
        title: str,
        detail: str = "",
        kind: str = "success",
        duration: float = 2.2,
        anchor: Optional[Tuple[int, int]] = None,
    ) -> None:
        """Display a toast. ``anchor`` is a screen point that picks the monitor."""
        try:
            self._show(title, detail, kind, duration, anchor)
        except tk.TclError:
            pass
        except Exception:
            log.exception("Could not display notification")

    def hide(self) -> None:
        self._generation += 1
        window, self._win = self._win, None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    # -- internals -------------------------------------------------------
    def _after(self, delay_ms: int, callback: Callable[[], None]) -> None:
        try:
            self.root.after(delay_ms, callback)
        except tk.TclError:
            pass

    def _show(
        self,
        title: str,
        detail: str,
        kind: str,
        duration: float,
        anchor: Optional[Tuple[int, int]],
    ) -> None:
        self.hide()
        self._generation += 1
        generation = self._generation

        accent, glyph, glyph_fg = _KINDS.get(kind, _KINDS["info"])
        title_font = tkfont.Font(root=self.root, family="Segoe UI", size=11, weight="bold")
        detail_font = tkfont.Font(root=self.root, family="Segoe UI", size=9)
        glyph_font = tkfont.Font(root=self.root, family="Segoe UI", size=11, weight="bold")

        title = _elide(title_font, title, self.MAX_TEXT_WIDTH)
        detail = _elide(detail_font, detail, self.MAX_TEXT_WIDTH) if detail else ""
        text_width = max(
            title_font.measure(title),
            detail_font.measure(detail) if detail else 0,
        )
        title_height = title_font.metrics("linespace")
        detail_height = detail_font.metrics("linespace") if detail else 0
        gap = 2 if detail else 0
        left = 58
        width = max(220, left + text_width + 20)
        height = 14 + title_height + gap + detail_height + 14

        window = tk.Toplevel(self.root)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        try:
            window.attributes("-transparentcolor", _TRANSPARENT)
        except tk.TclError:
            pass
        window.configure(bg=_TRANSPARENT)

        canvas = tk.Canvas(
            window, width=width, height=height, bg=_TRANSPARENT, highlightthickness=0, bd=0
        )
        canvas.pack()

        _rounded_rect(
            canvas, 1, 1, width - 1, height - 1, 12,
            fill=_CARD_BG, outline=_CARD_BORDER, width=1,
        )

        if detail:
            icon_center_y = 14 + title_height // 2 + 1
            canvas.create_text(left, 14, text=title, fill=_TITLE_FG, font=title_font, anchor="nw")
            canvas.create_text(
                left, 14 + title_height + gap, text=detail,
                fill=_DETAIL_FG, font=detail_font, anchor="nw",
            )
        else:
            icon_center_y = height // 2
            canvas.create_text(left, height // 2, text=title, fill=_TITLE_FG, font=title_font, anchor="w")

        radius = 14
        icon_center_x = 18 + radius
        canvas.create_oval(
            icon_center_x - radius, icon_center_y - radius,
            icon_center_x + radius, icon_center_y + radius,
            fill=accent, outline="",
        )
        canvas.create_text(
            icon_center_x, icon_center_y, text=glyph, fill=glyph_fg, font=glyph_font, anchor="center"
        )

        # Position on the monitor that contains the anchor point (selection
        # centre), falling back to the monitor under the mouse pointer.
        if anchor is not None:
            anchor_x, anchor_y = int(anchor[0]), int(anchor[1])
        else:
            anchor_x, anchor_y = winapi.cursor_pos()
        work = winapi.monitor_work_area_at(anchor_x, anchor_y)
        if not work:
            work = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        margin = 24
        x = max(work[0] + 8, work[2] - width - margin)
        y = max(work[1] + 8, work[3] - height - margin)

        window.geometry(f"{width}x{height}+{x}+{y}")
        window.attributes("-alpha", 0.0)
        self._win = window
        window.deiconify()
        window.update_idletasks()
        winapi.make_no_activate(window)
        window.lift()

        fade_in_steps = (0.3, 0.6, 0.82, 0.95)
        fade_out_steps = (0.75, 0.5, 0.25, 0.08, 0.0)
        hold_ms = int(max(0.5, float(duration)) * 1000)

        def fade_in(index: int) -> None:
            if generation != self._generation or self._win is None:
                return
            if index >= len(fade_in_steps):
                self._after(hold_ms, lambda: fade_out(0))
                return
            try:
                self._win.attributes("-alpha", fade_in_steps[index])
            except tk.TclError:
                return
            self._after(25, lambda: fade_in(index + 1))

        def fade_out(index: int) -> None:
            if generation != self._generation:
                return
            if index >= len(fade_out_steps) or self._win is None:
                self.hide()
                return
            try:
                self._win.attributes("-alpha", fade_out_steps[index])
            except tk.TclError:
                self.hide()
                return
            self._after(30, lambda: fade_out(index + 1))

        fade_in(0)
