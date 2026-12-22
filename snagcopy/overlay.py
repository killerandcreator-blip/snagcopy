"""Fullscreen region-selection overlay.

When the hotkey fires, the application freezes one screenshot of the whole
virtual desktop and hands it to :class:`SelectionOverlay`. The overlay shows
that screenshot a little darker across the screen and reveals the original,
full-brightness pixels inside the selection rectangle. On release the callback
receives the selection in *image* pixels (or ``None`` when cancelled).

Using a frozen screenshot as the overlay background means:

* what the user selects is exactly what OCR receives (even for video or
  animations), and
* only one screenshot is taken per activation - nothing is captured while
  the user drags.
"""

from __future__ import annotations

import logging
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, List, Optional, Tuple

from PIL import Image, ImageEnhance, ImageTk

from . import winapi

log = logging.getLogger(__name__)

Box = Tuple[int, int, int, int]

# Brightness factor for the area outside the selection. Every RGB channel is
# scaled by the same amount, so the screen only gets darker - no tint is added.
DIM_BRIGHTNESS = 0.55
ACCENT = "#4c9aff"
SHADOW = "#000000"
LABEL_BG = "#0f172a"
LABEL_FG = "#f8fafc"
HINT_BG = "#0f172a"
HINT_FG = "#e2e8f0"
HANDLE_FILL = "#ffffff"

MIN_SIZE = 4  # selections smaller than this (px) are treated as a cancel
HANDLE_SIZE = 8
HANDLE_HALF = HANDLE_SIZE // 2


class SelectionOverlay:
    """Modal, always-on-top selection rectangle over a frozen screenshot.

    ``on_done`` is called exactly once with ``(left, top, right, bottom)`` in
    the coordinate space of ``image``, or ``None`` if the user cancelled.
    """

    def __init__(
        self,
        root: tk.Tk,
        image: Image.Image,
        virtual_rect: Box,
        on_done: Callable[[Optional[Box]], None],
    ) -> None:
        self._image = image
        self._vx, self._vy, self._vw, self._vh = (int(value) for value in virtual_rect)
        self._on_done = on_done
        self._finished = False
        self._dragging = False
        self._start = (0, 0)
        self._result: Optional[Box] = None
        self._hint_visible = True
        self._focus_job = None
        self._win: Optional[tk.Toplevel] = tk.Toplevel(root)

        # Mapping between overlay pixels and screenshot pixels (1.0 normally;
        # differs only if the process could not become DPI aware).
        self._sx = image.width / float(max(1, self._vw))
        self._sy = image.height / float(max(1, self._vh))

        win = self._win
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{self._vw}x{self._vh}{self._vx:+d}{self._vy:+d}")
        win.configure(bg="#000000")

        self._canvas = tk.Canvas(
            win,
            width=self._vw,
            height=self._vh,
            bg="#000000",
            highlightthickness=0,
            bd=0,
            cursor="crosshair",
        )
        self._canvas.pack(fill="both", expand=True)

        # Smooth, neutral dim: a brightness-reduced copy of the screenshot is
        # the base layer. Scaling each channel equally darkens the picture
        # without a blue/black tint or the grain of a stippled pattern.
        # (The original full screenshot is not converted to a Tk image at all;
        # only the crop inside the selection is shown at normal brightness.)
        dimmed = ImageEnhance.Brightness(image).enhance(DIM_BRIGHTNESS)
        self._dim_photo = ImageTk.PhotoImage(dimmed, master=win)
        canvas = self._canvas
        canvas.create_image(0, 0, anchor="nw", image=self._dim_photo)

        # Full-brightness crop of the current selection, shown on top of the
        # dimmed base while dragging.
        self._bright_photo = None
        self._bright_item = canvas.create_image(
            0, 0, anchor="nw", image=self._dim_photo, state="hidden"
        )

        # Crosshair guides shown at the cursor while dragging
        self._guide_v = canvas.create_line(
            0, 0, 0, 0, fill="#ffffff", width=1, dash=(4, 4), state="hidden"
        )
        self._guide_h = canvas.create_line(
            0, 0, 0, 0, fill="#ffffff", width=1, dash=(4, 4), state="hidden"
        )

        # Selection frame: dark outer line for contrast, accent inner line
        self._sel_shadow = canvas.create_rectangle(
            0, 0, 0, 0, outline=SHADOW, width=4, state="hidden"
        )
        self._sel_line = canvas.create_rectangle(
            0, 0, 0, 0, outline=ACCENT, width=2, state="hidden"
        )
        self._handles: List[int] = [
            canvas.create_rectangle(
                0, 0, 0, 0, fill=HANDLE_FILL, outline=ACCENT, width=1, state="hidden"
            )
            for _ in range(4)
        ]

        # Size label (e.g. "812 x 240")
        self._label_font = tkfont.Font(root=win, family="Segoe UI", size=-13, weight="bold")
        self._label_bg = canvas.create_rectangle(
            0, 0, 0, 0, fill=LABEL_BG, outline=ACCENT, width=1, state="hidden"
        )
        self._label_text = canvas.create_text(
            0, 0, text="", fill=LABEL_FG, font=self._label_font, anchor="nw", state="hidden"
        )

        # Instruction hint, centred horizontally on the primary monitor
        self._hint_font = tkfont.Font(root=win, family="Segoe UI", size=-15)
        hint = "Drag to select text   \u2022   Esc or right-click to cancel"
        primary_w, _primary_h = winapi.primary_screen_size()
        center_x = primary_w // 2 - self._vx
        hint_w = self._hint_font.measure(hint)
        hint_h = self._hint_font.metrics("linespace")
        hx1 = max(8, center_x - hint_w // 2 - 16)
        hx2 = min(self._vw - 8, center_x + hint_w // 2 + 16)
        hy1 = max(8, 40 - self._vy - hint_h // 2 - 8)
        hy2 = min(self._vh - 8, hy1 + hint_h + 16)
        self._hint_ids = [
            canvas.create_rectangle(hx1, hy1, hx2, hy2, fill=HINT_BG, outline=ACCENT, width=1),
            canvas.create_text(
                (hx1 + hx2) // 2, (hy1 + hy2) // 2, text=hint, fill=HINT_FG,
                font=self._hint_font, anchor="center",
            ),
        ]

        # Events
        canvas.bind("<ButtonPress-1>", self._on_press)
        canvas.bind("<B1-Motion>", self._on_drag)
        canvas.bind("<ButtonRelease-1>", self._on_release)
        canvas.bind("<ButtonRelease-2>", self._on_cancel_event)
        canvas.bind("<ButtonRelease-3>", self._on_cancel_event)
        win.bind("<Escape>", self._on_cancel_event)
        win.bind("<Button-2>", self._on_cancel_event)
        win.bind("<Button-3>", self._on_cancel_event)

        # Show the overlay and take keyboard focus
        win.deiconify()
        win.update_idletasks()
        win.lift()
        win.attributes("-topmost", True)
        winapi.force_foreground(win)
        try:
            win.grab_set()
        except tk.TclError:
            pass
        self._focus_job = win.after(40, self._ensure_focus)

    # -- public API ------------------------------------------------------
    def cancel(self) -> None:
        self._finish(None)

    def is_open(self) -> bool:
        if self._finished or self._win is None:
            return False
        try:
            return bool(self._win.winfo_exists())
        except tk.TclError:
            return False

    def is_finishing(self) -> bool:
        """True after completion was requested but window destruction is pending."""
        return self._finished and self._win is not None

    def is_abandoned(self) -> bool:
        """True if the window disappeared without going through _finish()."""
        if self._win is None:
            return True
        if self._finished:
            return False
        try:
            return not bool(self._win.winfo_exists())
        except tk.TclError:
            return True

    # -- focus -----------------------------------------------------------
    def _ensure_focus(self) -> None:
        self._focus_job = None
        if self._finished or self._win is None:
            return
        try:
            winapi.force_foreground(self._win)
        except tk.TclError:
            pass

    # -- input handlers --------------------------------------------------
    def _on_press(self, event) -> str:
        if self._finished:
            return "break"
        self._dragging = True
        self._start = self._clamp(event.x, event.y)
        self._hide_hint()
        self._update_box(self._start[0], self._start[1], self._start[0], self._start[1])
        return "break"

    def _on_drag(self, event) -> str:
        if self._finished or not self._dragging:
            return "break"
        x, y = self._clamp(event.x, event.y)
        self._update_box(self._start[0], self._start[1], x, y)
        return "break"

    def _on_release(self, event) -> str:
        if self._finished or not self._dragging:
            return "break"
        self._dragging = False
        x, y = self._clamp(event.x, event.y)
        left, right = sorted((self._start[0], x))
        top, bottom = sorted((self._start[1], y))
        if (right - left) < MIN_SIZE or (bottom - top) < MIN_SIZE:
            self._finish(None)
            return "break"
        self._update_box(left, top, right, bottom)
        self._finish(self._image_box(left, top, right, bottom))
        return "break"

    def _on_cancel_event(self, event=None) -> str:
        self.cancel()
        return "break"

    # -- drawing ---------------------------------------------------------
    def _clamp(self, x, y) -> Tuple[int, int]:
        return (
            min(max(int(x), 0), self._vw),
            min(max(int(y), 0), self._vh),
        )

    def _image_box(self, left: int, top: int, right: int, bottom: int) -> Box:
        """Convert a rectangle in overlay pixels to screenshot pixels."""
        img_left = max(0, min(self._image.width - 1, int(round(left * self._sx))))
        img_top = max(0, min(self._image.height - 1, int(round(top * self._sy))))
        img_right = max(img_left + 1, min(self._image.width, int(round(right * self._sx))))
        img_bottom = max(img_top + 1, min(self._image.height, int(round(bottom * self._sy))))
        return img_left, img_top, img_right, img_bottom

    def _show_bright(self, left: int, top: int, right: int, bottom: int) -> None:
        """Reveal the original, full-brightness pixels inside the selection."""
        crop = self._image.crop(self._image_box(left, top, right, bottom))
        width, height = right - left, bottom - top
        # Normally 1:1; only the non-DPI-aware fallback scales slightly.
        if crop.size != (width, height):
            crop = crop.resize((max(1, width), max(1, height)), Image.BILINEAR)
        photo = ImageTk.PhotoImage(crop, master=self._win)
        canvas = self._canvas
        canvas.itemconfigure(self._bright_item, image=photo)
        canvas.coords(self._bright_item, int(left), int(top))
        canvas.itemconfigure(self._bright_item, state="normal")
        self._bright_photo = photo

    def _hide_bright(self) -> None:
        self._canvas.itemconfigure(self._bright_item, state="hidden")

    def _hide_hint(self) -> None:
        if not self._hint_visible:
            return
        self._hint_visible = False
        for item in self._hint_ids:
            self._canvas.itemconfigure(item, state="hidden")

    def _update_box(self, x1: int, y1: int, x2: int, y2: int) -> None:
        canvas = self._canvas
        left, right = (x1, x2) if x1 <= x2 else (x2, x1)
        top, bottom = (y1, y2) if y1 <= y2 else (y2, y1)
        width, height = right - left, bottom - top
        vw, vh = self._vw, self._vh

        if width <= 0 and height <= 0:
            # Mouse is down but no drag yet: the dimmed base stays, the hint
            # has already been hidden by _on_press.
            self._hide_bright()
            canvas.coords(self._guide_v, left, 0, left, vh)
            canvas.coords(self._guide_h, 0, top, vw, top)
            canvas.itemconfigure(self._guide_v, state="normal")
            canvas.itemconfigure(self._guide_h, state="normal")
            self._hide_selection()
            return

        canvas.coords(self._guide_v, left, 0, left, vh)
        canvas.coords(self._guide_h, 0, top, vw, top)
        canvas.itemconfigure(self._guide_v, state="normal")
        canvas.itemconfigure(self._guide_h, state="normal")

        if width < 1 or height < 1:
            self._hide_bright()
            self._hide_selection()
            return

        # The selection shows the frozen screenshot at its original brightness;
        # everything else stays on the dimmed base layer.
        self._show_bright(left, top, right, bottom)

        canvas.coords(self._sel_shadow, left, top, right, bottom)
        canvas.coords(self._sel_line, left, top, right, bottom)
        canvas.itemconfigure(self._sel_shadow, state="normal")
        canvas.itemconfigure(self._sel_line, state="normal")

        corners = ((left, top), (right, top), (left, bottom), (right, bottom))
        for item, (cx, cy) in zip(self._handles, corners):
            canvas.coords(
                item, cx - HANDLE_HALF, cy - HANDLE_HALF, cx + HANDLE_HALF, cy + HANDLE_HALF
            )
            canvas.itemconfigure(item, state="normal")

        label = f"{width}  \u00d7  {height}"
        text_w = self._label_font.measure(label)
        text_h = self._label_font.metrics("linespace")
        label_w, label_h = text_w + 16, text_h + 8
        label_x = min(max(8, left), max(8, vw - label_w - 8))
        label_y = top - label_h - 8
        if label_y < 8:
            label_y = bottom + 8
        if label_y + label_h > vh - 8:
            label_y = max(8, top + 8)
        canvas.coords(self._label_bg, label_x, label_y, label_x + label_w, label_y + label_h)
        canvas.coords(self._label_text, label_x + 8, label_y + 4)
        canvas.itemconfigure(self._label_text, text=label)
        canvas.itemconfigure(self._label_bg, state="normal")
        canvas.itemconfigure(self._label_text, state="normal")

    def _hide_selection(self) -> None:
        canvas = self._canvas
        for item in (self._sel_shadow, self._sel_line, self._label_bg, self._label_text, *self._handles):
            canvas.itemconfigure(item, state="hidden")

    # -- teardown --------------------------------------------------------
    def _finish(self, box: Optional[Box]) -> None:
        if self._finished:
            return
        self._finished = True
        self._dragging = False
        self._result = box
        win = self._win
        if win is None:
            self._complete()
            return
        try:
            win.grab_release()
        except tk.TclError:
            pass
        try:
            win.withdraw()
        except tk.TclError:
            pass
        # Destroying the window from inside its own event callback can upset
        # Tk, so finish on the next idle cycle.
        try:
            win.after(1, self._complete)
        except tk.TclError:
            self._complete()

    def _complete(self) -> None:
        box, self._result = self._result, None
        callback, self._on_done = self._on_done, None
        win, self._win = self._win, None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass
        if callback is not None:
            try:
                callback(box)
            except Exception:
                log.exception("Overlay completion callback failed")
