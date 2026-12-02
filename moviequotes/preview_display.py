"""Emulator window: each frame at 800x480 inside a dark bezel.

Frames are shown in the panel's measured ink colors (grey paper, muted inks) so the
preview looks like the real frame. Space shows the next quote now, C toggles between panel
colors and the pure colors the card is drawn in, Esc quits. Scheduling uses Tk's after(),
never sleep(), so the window stays responsive.
"""

from __future__ import annotations

import sys
import tkinter as tk
from typing import Callable

from PIL import Image, ImageTk

from .display import Display
from .palette import PANEL_COLORS, to_panel_colors
from .renderer import HEIGHT, WIDTH

BEZEL = 36
BEZEL_COLOR = "#1c1c1e"
TITLE = "Movie Quote Frame  —  Space: next quote  ·  C: panel/pure colors  ·  Esc: quit"
FLASH_COLORS = tuple("#%02x%02x%02x" % PANEL_COLORS[i] for i in (0, 1))  # panel black, white


def _make_dpi_aware() -> None:
    """Stop Windows display scaling from blurring the frame, so one image pixel is one
    screen pixel, as on the panel."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


class PreviewDisplay(Display):
    def __init__(self, flash_ms: int = 250) -> None:
        """flash_ms: how long each flash color (black, then white) shows before a new
        frame; 0 turns the flash off."""
        _make_dpi_aware()
        self.flash_ms = flash_ms
        self._root = tk.Tk()
        self._root.title(TITLE)
        self._root.configure(bg=BEZEL_COLOR)
        self._root.resizable(False, False)

        self._canvas = tk.Canvas(self._root, width=WIDTH, height=HEIGHT, bg="white",
                                 highlightthickness=0, borderwidth=0)
        self._canvas.pack(padx=BEZEL, pady=BEZEL)
        self._image_item = self._canvas.create_image(0, 0, anchor="nw")
        self._cover = self._canvas.create_rectangle(0, 0, WIDTH, HEIGHT, width=0, state="hidden")
        self._photo: ImageTk.PhotoImage | None = None
        self._frame: Image.Image | None = None  # last frame, as drawn (pure colors)
        self.panel_colors = True

        self._flash_jobs: list[str] = []
        self._timer: str | None = None
        self._next_image: Callable[[], Image.Image] | None = None
        self._interval_ms = 0

        self._root.bind("<Escape>", lambda _e: self.close())
        self._root.bind("<KeyPress-c>", lambda _e: self.toggle_colors())
        self._root.bind("<KeyPress-C>", lambda _e: self.toggle_colors())
        self._root.protocol("WM_DELETE_WINDOW", self.close)

    # --- Display ------------------------------------------------------------

    def show(self, image: Image.Image) -> None:
        if image.size != (WIDTH, HEIGHT):
            raise ValueError(f"expected a {WIDTH}x{HEIGHT} image, got {image.size}")
        self._cancel_flash()
        self._frame = image
        photo = self._photo_for(image)
        if not self.flash_ms:
            self._put(photo)
            return
        black, white = FLASH_COLORS if self.panel_colors else ("#000000", "#ffffff")
        self._cover_with(black)
        self._flash_jobs = [
            self._root.after(self.flash_ms, self._cover_with, white),
            self._root.after(2 * self.flash_ms, self._put, photo),
        ]

    def toggle_colors(self) -> None:
        """Switch between the panel's measured colors and the pure drawing colors."""
        self.panel_colors = not self.panel_colors
        if self._frame is not None and not self._flash_jobs:
            self._put(self._photo_for(self._frame))

    def run(self, next_image: Callable[[], Image.Image], interval_s: float) -> None:
        self._next_image = next_image
        self._interval_ms = max(1, round(interval_s * 1000))
        self._root.bind("<space>", lambda _e: self._advance())
        self._root.after_idle(self._advance)
        self._root.after_idle(self._bring_to_front)
        self._root.after(200, self._heartbeat)
        self._root.mainloop()

    def close(self) -> None:
        self._cancel_flash()
        if self._timer:
            self._root.after_cancel(self._timer)
            self._timer = None
        self._root.destroy()

    # --- internals ----------------------------------------------------------

    def _advance(self) -> None:
        """Show the next frame and restart the countdown (so Space resets the timer)."""
        if self._timer:
            self._root.after_cancel(self._timer)
        # Schedule first: if building the frame fails, Tk prints the error and the
        # loop keeps going.
        self._timer = self._root.after(self._interval_ms, self._advance)
        self.show(self._next_image())

    def _photo_for(self, image: Image.Image) -> ImageTk.PhotoImage:
        shown = to_panel_colors(image) if self.panel_colors else image.convert("RGB")
        return ImageTk.PhotoImage(shown, master=self._root)

    def _put(self, photo: ImageTk.PhotoImage) -> None:
        self._photo = photo  # keep a reference or Tk drops the image
        self._canvas.itemconfigure(self._image_item, image=photo)
        self._canvas.itemconfigure(self._cover, state="hidden")
        self._flash_jobs = []

    def _cover_with(self, color: str) -> None:
        self._canvas.itemconfigure(self._cover, fill=color, state="normal")

    def _cancel_flash(self) -> None:
        for job in self._flash_jobs:
            self._root.after_cancel(job)
        self._flash_jobs = []

    def _bring_to_front(self) -> None:
        """Windows often opens Tk windows behind the terminal; raise it so Space works."""
        self._root.lift()
        self._root.attributes("-topmost", True)
        self._root.after_idle(self._root.attributes, "-topmost", False)
        self._root.focus_force()

    def _heartbeat(self) -> None:
        """Run a little Python regularly so Ctrl+C in the terminal is noticed."""
        self._root.after(200, self._heartbeat)
