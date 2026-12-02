"""The real Inky Impression panel. Only used on the Pi; untested until the hardware arrives."""

from __future__ import annotations

from PIL import Image

from .display import Display
from .palette import to_indexed
from .renderer import HEIGHT, WIDTH


class InkyDisplay(Display):
    def __init__(self) -> None:
        try:
            from inky.auto import auto  # Pi only: installed by Pimoroni's install.sh
        except ImportError as e:
            raise RuntimeError(
                'display = "inky" needs Pimoroni\'s inky library, which is installed only on '
                'the Pi. Use display = "preview" on Windows.'
            ) from e
        self._panel = auto()
        size = (getattr(self._panel, "width", WIDTH), getattr(self._panel, "height", HEIGHT))
        if size != (WIDTH, HEIGHT):
            raise RuntimeError(f"expected an {WIDTH}x{HEIGHT} panel, found {size[0]}x{size[1]}")

    def show(self, image: Image.Image) -> None:
        # A 6-color palette image tells inky the inks are already chosen, so it skips its
        # own dithering and the panel shows exactly what the preview showed. (An RGB image
        # would be dithered again.) A Spectra 6 refresh takes roughly 20-30 s; show()
        # blocks until it's done.
        self._panel.set_image(to_indexed(image))
        self._panel.show()
