"""Main loop: every N minutes pick a film, get a quote, render it, show it.

    python -m moviequotes

Films are the favorites in config.toml, with quotes from Wikiquote, until the Letterboxd
ratings source exists. With no favorites set, it cycles through the sample quotes.
"""

from __future__ import annotations

from .config import load_config
from .display import make_display
from .picker import CardPicker
from .quotes import QuoteSource
from .samples import sample_cards, sample_poster


def main() -> None:
    config = load_config()
    display = make_display(config)
    if config.favorites:
        next_image = CardPicker(config.favorites, QuoteSource(), poster_for=sample_poster).next_card
    else:
        cards = sample_cards()
        next_image = lambda: next(cards)  # noqa: E731
    try:
        display.run(next_image, config.interval_minutes * 60)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
