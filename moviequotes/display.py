"""The display interface. Backends are imported lazily: tkinter isn't installed on
Raspberry Pi OS Lite, and inky isn't installed on Windows."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Callable

from PIL import Image

from .config import Config


class Display(ABC):
    @abstractmethod
    def show(self, image: Image.Image) -> None:
        """Put one 800x480 frame on screen."""

    def run(self, next_image: Callable[[], Image.Image], interval_s: float) -> None:
        """Show a new frame every interval_s seconds, forever."""
        while True:
            self.show(next_image())
            time.sleep(interval_s)


def make_display(config: Config) -> Display:
    if config.display == "preview":
        from .preview_display import PreviewDisplay
        return PreviewDisplay(flash_ms=250 if config.flash else 0)
    if config.display == "inky":
        from .inky_display import InkyDisplay
        return InkyDisplay()
    raise ValueError(f"unknown display {config.display!r}")
