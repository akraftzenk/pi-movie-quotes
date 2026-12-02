import unittest

from PIL import Image

from moviequotes.models import Film
from moviequotes.palette import GREEN, SPECTRA_6, WHITE, YELLOW
from moviequotes.renderer import (
    HEIGHT,
    MARGIN,
    MAX_QUOTE_CHARS,
    POSTER_BORDER,
    POSTER_BOX,
    POSTER_QUOTE_BOX,
    POSTER_QUOTE_MAX_SIZE,
    QUOTE_BOX,
    RULE_Y,
    WIDTH,
    QuoteDoesNotFit,
    _title_font,
    _year_font,
    YEAR_GAP,
    clean_quote,
    fit_quote,
    fit_title,
    quote_length_ok,
    render,
)

FILM = Film("The Big Lebowski", 1998, 4.5)


class RenderTests(unittest.TestCase):
    def test_canvas_size_and_mode(self):
        image = render("Well, sir, it's this rug I had. It really tied the room together.", FILM)
        self.assertEqual(image.size, (WIDTH, HEIGHT))
        self.assertEqual(image.mode, "RGB")

    def test_only_spectra_colors(self):
        image = render("Well, sir, it's this rug I had. It really tied the room together.", FILM)
        colors = {color for _, color in image.getcolors(maxcolors=WIDTH * HEIGHT)}
        self.assertTrue(colors <= set(SPECTRA_6), colors - set(SPECTRA_6))

    def test_longest_allowed_quote_fits(self):
        quote = ("Word " * 60)[:MAX_QUOTE_CHARS].strip()
        font, lines, line_h = fit_quote(quote)
        box_w = QUOTE_BOX[2] - QUOTE_BOX[0]
        for line in lines:
            self.assertLessEqual(font.getlength(line), box_w)

    def test_unbreakable_word_raises(self):
        with self.assertRaises(QuoteDoesNotFit):
            fit_quote("x" * 200)

    def test_missing_year_and_rating(self):
        render("A film with no year and no rating should still render.", Film("Untitled"))


def _photo_like_poster() -> Image.Image:
    """A smooth color gradient: the worst case for a 6-color palette, so dithering kicks in."""
    gradient = Image.linear_gradient("L").resize((300, 450))
    return Image.merge("RGB", (gradient, gradient.rotate(90), gradient.transpose(Image.Transpose.FLIP_TOP_BOTTOM)))


class PosterTests(unittest.TestCase):
    QUOTE = "Vizzini: Inconceivable!\nInigo: You keep using that word. I do not think it means what you think it means."

    def test_only_spectra_colors_with_poster(self):
        image = render(self.QUOTE, FILM, _photo_like_poster())
        colors = {color for _, color in image.getcolors(maxcolors=WIDTH * HEIGHT)}
        self.assertTrue(colors <= set(SPECTRA_6), colors - set(SPECTRA_6))

    def test_poster_is_dithered_into_its_box(self):
        image = render(self.QUOTE, FILM, _photo_like_poster())
        poster_area = image.crop(POSTER_BOX)
        self.assertGreaterEqual(len(poster_area.getcolors()), 4)

    def test_quote_stays_right_of_poster_and_inside_margin(self):
        image = render(self.QUOTE, FILM, _photo_like_poster())
        # Everything between the poster border and the column's right edge, above the rule,
        # is mark or quote; nothing drawn right of the margin.
        gutter = image.crop((POSTER_BOX[2] + POSTER_BORDER, 0, POSTER_BOX[2] + 12, RULE_Y - 4))
        self.assertEqual(gutter.getcolors(), [(gutter.width * gutter.height, WHITE)])
        right = image.crop((WIDTH - MARGIN + 1, 0, WIDTH, RULE_Y - 4))
        self.assertEqual(right.getcolors(), [(right.width * right.height, WHITE)])

    def test_longest_allowed_quote_fits_beside_poster(self):
        quote = ("Word " * 60)[:MAX_QUOTE_CHARS].strip()
        font, lines, _ = fit_quote(quote, POSTER_QUOTE_BOX, POSTER_QUOTE_MAX_SIZE)
        box_w = POSTER_QUOTE_BOX[2] - POSTER_QUOTE_BOX[0]
        for line in lines:
            self.assertLessEqual(font.getlength(line), box_w)

    def test_stars_are_yellow(self):
        image = render("I'm gonna make him an offer he can't refuse.", Film("The Godfather", 1972, 5.0))
        footer = image.crop((WIDTH // 2, RULE_Y + 4, WIDTH, HEIGHT))
        colors = {color for _, color in footer.getcolors()}
        self.assertIn(YELLOW, colors)
        self.assertNotIn(GREEN, colors)


class TextTests(unittest.TestCase):
    def test_length_filter(self):
        self.assertFalse(quote_length_ok("Here's looking at you, kid."))
        self.assertTrue(quote_length_ok("I'm gonna make him an offer he can't refuse."))
        self.assertFalse(quote_length_ok("a" * (MAX_QUOTE_CHARS + 1)))

    def test_smart_quotes(self):
        self.assertEqual(clean_quote('He said "don\'t".'), "He said “don’t”.")

    def test_keeps_speaker_line_breaks(self):
        self.assertEqual(clean_quote("A:  hi \n\n B: there"), "A: hi\nB: there")


class TitleTests(unittest.TestCase):
    def test_long_title_fits_width(self):
        max_width = WIDTH - 2 * MARGIN - 200
        title = "Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb"
        size, text = fit_title(title, "1964", max_width)
        width = _title_font(size).getlength(text) + YEAR_GAP + _year_font(size).getlength("1964")
        self.assertLessEqual(width, max_width)
        self.assertTrue(text.endswith("…"))

    def test_short_title_untouched(self):
        size, text = fit_title("Jaws", "1975", 600)
        self.assertEqual(text, "JAWS")


if __name__ == "__main__":
    unittest.main()
