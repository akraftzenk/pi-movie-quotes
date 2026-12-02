"""The six colors the Inky Impression 7.3" (Spectra 6) panel can show."""

from PIL import Image

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
RED = (255, 0, 0)
YELLOW = (255, 255, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)

SPECTRA_6 = (BLACK, WHITE, RED, YELLOW, GREEN, BLUE)


def _palette_image() -> Image.Image:
    flat = [channel for color in SPECTRA_6 for channel in color]
    # Pad the 256-entry palette by repeating black so padding can never add a new color.
    flat += list(BLACK) * (256 - len(SPECTRA_6))
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat)
    return pal


_PALETTE_IMAGE = _palette_image()


def to_spectra(image: Image.Image, dither: bool = False) -> Image.Image:
    """Reduce an image to the Spectra 6 colors, returned as RGB.

    Use dither=False for flat text and shapes (crisp edges) and dither=True for
    photos or gradients.
    """
    mode = Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE
    return image.convert("RGB").quantize(palette=_PALETTE_IMAGE, dither=mode).convert("RGB")
