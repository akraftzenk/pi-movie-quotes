"""Render sample quote cards to output/ as PNGs.

    python -m moviequotes.samples

Posters come from OMDb (see posters.py); without an OMDb key, cards render in the
no-poster layout.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path

from PIL import Image

from .models import Film
from .renderer import QuoteDoesNotFit, quote_length_ok, render

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"

SAMPLES: list[tuple[str, Film]] = [
    ("Well, sir, it's this rug I had. It really tied the room together.",
     Film("The Big Lebowski", 1998, 4.5)),
    ("Look, let me explain something to you. I'm not Mr. Lebowski. You're Mr. Lebowski. "
     "I'm the Dude. So that's what you call me. That, or His Dudeness, Duder or El Duderino, "
     "if you're not into the whole brevity thing.",
     Film("The Big Lebowski", 1998, 4.5)),
    ("Vizzini: Inconceivable!\nInigo: You keep using that word. "
     "I do not think it means what you think it means.",
     Film("The Princess Bride", 1987, 4.0)),
    ("Gentlemen, you can't fight in here! This is the War Room!",
     Film("Dr. Strangelove or: How I Learned to Stop Worrying and Love the Bomb", 1964, 5.0)),
    ("I'm gonna make him an offer he can't refuse.",
     Film("The Godfather", 1972, 3.5)),
    ("I'm as mad as hell, and I'm not going to take this anymore!",
     Film("Network", 1976, 0.5)),
    ("Here's looking at you, kid.",  # too short: should be skipped
     Film("Casablanca", 1942, 5.0)),
    ("A film with no year and no rating should still lay out cleanly on the card.",
     Film("Untitled Test")),
]


def sample_cards(poster_for: Callable[[Film], Image.Image | None] = lambda film: None,
                 ) -> Iterator[Image.Image]:
    """Rendered sample cards, round and round, skipping any that don't fit."""
    while True:
        shown = 0
        for quote, film in SAMPLES:
            if not quote_length_ok(quote):
                continue
            try:
                image = render(quote, film, poster_for(film))
            except QuoteDoesNotFit:
                continue
            shown += 1
            yield image
        if not shown:
            raise RuntimeError("no sample quote fits the card")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def main() -> None:
    from .config import load_config
    from .posters import poster_source

    poster_for = poster_source(load_config().max_posters).poster_for
    OUTPUT_DIR.mkdir(exist_ok=True)
    for i, (quote, film) in enumerate(SAMPLES, start=1):
        if not quote_length_ok(quote):
            print(f"skip  #{i} {film.title}: quote length out of range")
            continue
        try:
            image = render(quote, film, poster_for(film))
        except QuoteDoesNotFit:
            print(f"skip  #{i} {film.title}: quote doesn't fit")
            continue
        path = OUTPUT_DIR / f"sample_{i:02d}_{_slug(film.title)}.png"
        image.save(path)
        print(f"wrote {path.relative_to(OUTPUT_DIR.parent)}")


if __name__ == "__main__":
    main()
