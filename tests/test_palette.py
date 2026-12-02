import unittest

from PIL import Image

from moviequotes.models import Film
from moviequotes.palette import (
    PANEL_COLORS,
    SPECTRA_6,
    WHITE,
    to_indexed,
    to_panel_colors,
    to_spectra,
)
from moviequotes.renderer import HEIGHT, WIDTH, render

# Copied from Pimoroni's inky library (inky/inky_e673.py, MIT licensed).
INKY_DESATURATED_PALETTE = [
    [0, 0, 0], [255, 255, 255], [255, 255, 0], [255, 0, 0], [0, 0, 255], [0, 255, 0], [255, 255, 255]]
INKY_REMAP = [0, 1, 2, 3, 5, 6]


def inky_set_image_buffer(image: Image.Image) -> list[int]:
    """What inky's InkyE673.set_image() puts in its buffer for a "P" image (no numpy)."""
    palette_image = Image.new("P", (1, 1))
    palette_image.putpalette([c for color in INKY_DESATURATED_PALETTE for c in color])
    dither = Image.Dither.FLOYDSTEINBERG
    if len(image.palette.colors) == 6:
        dither = Image.Dither.NONE
    image = image.convert("RGB").quantize(6, palette=palette_image, dither=dither)
    return [INKY_REMAP[i] for i in image.get_flattened_data()]


def _gradient() -> Image.Image:
    g = Image.linear_gradient("L").resize((200, 300))
    return Image.merge("RGB", (g, g.rotate(90), g.transpose(Image.Transpose.FLIP_TOP_BOTTOM)))


class PaletteTests(unittest.TestCase):
    def test_indexed_has_exactly_the_six_inks(self):
        indexed = to_indexed(_gradient(), dither=True)
        self.assertEqual(indexed.mode, "P")
        self.assertEqual(len(indexed.palette.colors), 6)  # makes inky skip its own dithering
        self.assertLessEqual(max(indexed.get_flattened_data()), 5)

    def test_pure_colors_map_to_their_own_index(self):
        strip = Image.new("RGB", (6, 1))
        strip.putdata(SPECTRA_6)
        self.assertEqual(list(to_indexed(strip).get_flattened_data()), [0, 1, 2, 3, 4, 5])

    def test_inky_sends_our_inks_unchanged(self):
        card = render("Vizzini: Inconceivable!\nInigo: You keep using that word.",
                      Film("The Princess Bride", 1987, 4.0), poster=_gradient())
        indexed = to_indexed(card)
        expected = [INKY_REMAP[i] for i in indexed.get_flattened_data()]
        self.assertEqual(inky_set_image_buffer(indexed), expected)

    def test_panel_colors(self):
        card = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
        self.assertEqual(to_panel_colors(card).getpixel((0, 0)), PANEL_COLORS[1])

    def test_dithered_output_uses_pure_inks(self):
        colors = {c for _, c in to_spectra(_gradient(), dither=True).getcolors()}
        self.assertTrue(colors <= set(SPECTRA_6))
        self.assertGreaterEqual(len(colors), 5)


if __name__ == "__main__":
    unittest.main()
