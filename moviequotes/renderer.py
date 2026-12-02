"""Draws one quote card on an 800x480 canvas in the Spectra 6 palette."""

from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .models import Film
from .palette import BLACK, GREEN, RED, WHITE, to_spectra

WIDTH, HEIGHT = 800, 480
FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"

# Quotes outside this range are skipped by the quote source.
MIN_QUOTE_CHARS = 30
MAX_QUOTE_CHARS = 220

MARGIN = 48

# Quote area (left, top, right, bottom), centered on the canvas; the big quotation
# mark sits in the left gutter beside it.
QUOTE_BOX = (108, 40, WIDTH - 108, 356)
QUOTE_MAX_SIZE = 50
QUOTE_MIN_SIZE = 22
LINE_SPACING = 1.32

QUOTE_MARK_SIZE = 140
QUOTE_MARK_POS = (MARGIN - 10, 8)

RULE_Y = 378
FOOTER_TOP = 398
FOOTER_BOTTOM = HEIGHT - 36
TITLE_MAX_SIZE = 38
TITLE_MIN_SIZE = 24
YEAR_GAP = 14

STAR_RADIUS = 15
STAR_SPACING = 33

QUOTE_MARK_COLOR = RED
TEXT_COLOR = BLACK
STAR_COLOR = GREEN


class QuoteDoesNotFit(ValueError):
    """Raised when a quote can't fit even at the smallest font size."""


@lru_cache(maxsize=None)
def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def _quote_font(size: int) -> ImageFont.FreeTypeFont:
    return _font("Literata-MediumItalic.ttf", size)


def _title_font(size: int) -> ImageFont.FreeTypeFont:
    return _font("Oswald-SemiBold.ttf", size)


def _year_font(size: int) -> ImageFont.FreeTypeFont:
    return _font("Oswald-Regular.ttf", size)


# --- text cleanup ------------------------------------------------------------

def clean_quote(text: str) -> str:
    """Tidy whitespace and use typographic quotes; keeps line breaks between speakers."""
    lines = [" ".join(line.split()) for line in text.strip().splitlines()]
    text = "\n".join(line for line in lines if line)
    text = text.replace("--", "\u2014").replace("...", "\u2026")
    # Double quotes: opening after start/whitespace/open bracket, closing otherwise.
    text = re.sub(r'(^|[\s(\[\u2014])"', "\\1\u201c", text)
    text = text.replace('"', "\u201d")
    # Single quotes: same rule; everything else (apostrophes) becomes a right quote.
    text = re.sub(r"(^|[\s(\[\u2014])'", "\\1\u2018", text)
    text = text.replace("'", "\u2019")
    return text


def quote_length_ok(text: str) -> bool:
    return MIN_QUOTE_CHARS <= len(clean_quote(text)) <= MAX_QUOTE_CHARS


# --- layout -----------------------------------------------------------------

def _wrap(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str] | None:
    """Greedy word wrap. Returns None if a single word is wider than max_width."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        line = ""
        for word in words:
            trial = f"{line} {word}" if line else word
            if font.getlength(trial) <= max_width:
                line = trial
            elif not line:
                return None
            else:
                lines.append(line)
                line = word
                if font.getlength(line) > max_width:
                    return None
        if line:
            lines.append(line)
    return lines


def _balanced_wrap(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str] | None:
    """Wrap to the fewest lines, then narrow the width as far as possible without adding
    a line, so lines come out even instead of leaving one word dangling at the end."""
    lines = _wrap(text, font, max_width)
    if lines is None:
        return None
    lo, hi = 1, max_width
    while lo < hi:
        mid = (lo + hi) // 2
        trial = _wrap(text, font, mid)
        if trial is not None and len(trial) <= len(lines):
            hi = mid
        else:
            lo = mid + 1
    return _wrap(text, font, lo)


def fit_quote(text: str) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """Largest font size whose wrapped quote fits QUOTE_BOX. Returns (font, lines, line_height)."""
    left, top, right, bottom = QUOTE_BOX
    box_w, box_h = right - left, bottom - top
    for size in range(QUOTE_MAX_SIZE, QUOTE_MIN_SIZE - 1, -1):
        font = _quote_font(size)
        lines = _wrap(text, font, box_w)
        if not lines:
            continue
        line_h = round(size * LINE_SPACING)
        ascent, descent = font.getmetrics()
        block_h = (len(lines) - 1) * line_h + ascent + descent
        if block_h <= box_h:
            return font, _balanced_wrap(text, font, box_w), line_h
    raise QuoteDoesNotFit(text)


def fit_title(title: str, year: str, max_width: int) -> tuple[int, str]:
    """Pick a size where TITLE + year fit max_width, shrinking first and then truncating
    the title with an ellipsis. Returns (font size, title text)."""
    title = title.upper()

    def width(t: str, size: int) -> float:
        w = _title_font(size).getlength(t)
        return w + (YEAR_GAP + _year_font(size).getlength(year) if year else 0)

    for size in range(TITLE_MAX_SIZE, TITLE_MIN_SIZE - 1, -1):
        if width(title, size) <= max_width:
            return size, title
    size = TITLE_MIN_SIZE
    while title and width(title + "\u2026", size) > max_width:
        title = title[:-1]
    return size, title.rstrip(" :,-") + "\u2026"


# --- drawing ----------------------------------------------------------------

def _star_points(cx: float, cy: float, r_out: float, r_in: float) -> list[tuple[float, float]]:
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        r = r_out if i % 2 == 0 else r_in
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def _draw_star(image: Image.Image, cx: int, cy: int, half: bool = False) -> None:
    size = STAR_RADIUS * 2 + 2
    mask = Image.new("1", (size, size), 0)
    ImageDraw.Draw(mask).polygon(
        _star_points(size / 2, size / 2, STAR_RADIUS, STAR_RADIUS * 0.45), fill=1
    )
    if half:
        mask.paste(0, (size // 2, 0, size, size))
    image.paste(STAR_COLOR, (cx - size // 2, cy - size // 2), mask)


def stars_width(rating: float | None) -> int:
    if not rating:
        return 0
    count = math.ceil(_round_half(rating))
    return (count - 1) * STAR_SPACING + STAR_RADIUS * 2


def _round_half(rating: float) -> float:
    return max(0.0, min(5.0, round(rating * 2) / 2))


def _draw_rating(image: Image.Image, rating: float, right: int, cy: int) -> None:
    rating = _round_half(rating)
    whole, half = int(rating), rating % 1 != 0
    count = whole + (1 if half else 0)
    first_cx = right - stars_width(rating) + STAR_RADIUS
    for i in range(count):
        _draw_star(image, first_cx + i * STAR_SPACING, cy, half=(half and i == count - 1))


def render(quote: str, film: Film) -> Image.Image:
    """Render a quote card. Raises QuoteDoesNotFit if the quote is too long to fit."""
    text = clean_quote(quote)
    font, lines, line_h = fit_quote(text)

    image = Image.new("RGB", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # no anti-aliasing: the panel can't show in-between shades

    # Big opening quotation mark.
    draw.text(QUOTE_MARK_POS, "\u201c", font=_font("Literata-BoldQuotes.ttf", QUOTE_MARK_SIZE),
              fill=QUOTE_MARK_COLOR, anchor="la")

    # Quote, centered in its box.
    left, top, right, bottom = QUOTE_BOX
    ascent, descent = font.getmetrics()
    block_h = (len(lines) - 1) * line_h + ascent + descent
    y = top + (bottom - top - block_h) / 2
    center_x = (left + right) / 2
    for line in lines:
        draw.text((center_x, y), line, font=font, fill=TEXT_COLOR, anchor="ma")
        y += line_h

    # Rule between quote and footer.
    draw.line((MARGIN, RULE_Y, WIDTH - MARGIN, RULE_Y), fill=TEXT_COLOR, width=2)

    # Footer: TITLE  year ............ stars
    footer_mid = (FOOTER_TOP + FOOTER_BOTTOM) // 2
    rating_w = stars_width(film.rating)
    year_text = str(film.year) if film.year else ""
    available = WIDTH - 2 * MARGIN - (rating_w + 24 if rating_w else 0)

    title_size, title_text = fit_title(film.title, year_text, available)
    title_font = _title_font(title_size)
    draw.text((MARGIN, footer_mid), title_text, font=title_font, fill=TEXT_COLOR, anchor="lm")
    if year_text:
        x = MARGIN + title_font.getlength(title_text) + YEAR_GAP
        draw.text((x, footer_mid), year_text, font=_year_font(title_size),
                  fill=TEXT_COLOR, anchor="lm")

    if film.rating:
        _draw_rating(image, film.rating, WIDTH - MARGIN, footer_mid)

    return to_spectra(image)
