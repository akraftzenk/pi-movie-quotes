"""The six inks of the Inky Impression 7.3" (Spectra 6) panel.

Cards are drawn with a pure RGB stand-in for each ink (SPECTRA_6), so every pixel is exactly
one ink. Two other views of the same inks, both from Pimoroni's inky library
(inky/inky_e673.py, MIT licensed):

- PANEL_COLORS: how the inks really look on the panel (Pimoroni's measured palette, which
  their code calls SATURATED_PALETTE): grey paper, mustard yellow, brick red, dark blue and
  green. The emulator shows these so the preview looks like the frame, not a monitor.
- DITHER_COLORS: halfway between pure and measured, the palette inky's set_image() dithers
  photos against by default (saturation=0.5). Posters are dithered against these, so
  error diffusion works with colors close to what the panel can actually show.

All tuples are in Pimoroni's order, so index i is the color InkyDisplay sends as ink i.
"""

from PIL import Image

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
YELLOW = (255, 255, 0)
RED = (255, 0, 0)
BLUE = (0, 0, 255)
GREEN = (0, 255, 0)

SPECTRA_6 = (BLACK, WHITE, YELLOW, RED, BLUE, GREEN)

PANEL_COLORS = (
    (0, 0, 0),
    (161, 164, 165),
    (208, 190, 71),
    (156, 72, 75),
    (61, 59, 94),
    (58, 91, 70),
)

DITHER_SATURATION = 0.5
DITHER_COLORS = tuple(
    tuple(int(p * DITHER_SATURATION + q * (1 - DITHER_SATURATION)) for p, q in zip(panel, pure))
    for panel, pure in zip(PANEL_COLORS, SPECTRA_6)
)


def _palette_image(colors: tuple[tuple[int, int, int], ...]) -> Image.Image:
    pal = Image.new("P", (1, 1))
    pal.putpalette([channel for color in colors for channel in color])
    return pal


_PURE_PALETTE = _palette_image(SPECTRA_6)
_DITHER_PALETTE = _palette_image(DITHER_COLORS)


def to_indexed(image: Image.Image, dither: bool = False) -> Image.Image:
    """Map an image to the six inks as a "P" image (index = ink, palette = SPECTRA_6).

    dither=False snaps each pixel to the nearest pure ink (flat text and shapes);
    dither=True dithers against DITHER_COLORS (photos)."""
    rgb = image.convert("RGB")
    if dither:
        indexed = rgb.quantize(palette=_DITHER_PALETTE, dither=Image.Dither.FLOYDSTEINBERG)
    else:
        indexed = rgb.quantize(palette=_PURE_PALETTE, dither=Image.Dither.NONE)
    indexed.putpalette(_PURE_PALETTE.getpalette())
    return indexed


def to_spectra(image: Image.Image, dither: bool = False) -> Image.Image:
    """Reduce an image to the six inks, returned as RGB in their pure stand-in colors.

    Use dither=False for flat text and shapes (crisp edges) and dither=True for
    photos or gradients.
    """
    return to_indexed(image, dither).convert("RGB")


def to_panel_colors(image: Image.Image) -> Image.Image:
    """Show a card the way the panel will: each ink in its measured color."""
    indexed = to_indexed(image)
    indexed.putpalette([channel for color in PANEL_COLORS for channel in color])
    return indexed.convert("RGB")
