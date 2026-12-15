"""Main loop: every N minutes pick a film, get a quote, render it, show it.

    python -m moviequotes

Films are his favorites in config.toml plus his top-rated films on Letterboxd, with quotes
from Wikiquote. The film list is rechecked every hour; the ratings feed itself is fetched at
most once a day. With no favorites and no ratings, it cycles through the sample quotes.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PIL import Image

from .config import Config, load_config
from .display import make_display
from .models import Film
from .picker import CardPicker
from .quotes import QuoteSource
from .ratings import RatingsSource, films_to_show
from .posters import poster_source
from .samples import sample_cards

FILMS_CHECK_S = 3600


def film_lister(config: Config) -> Callable[[], list[Film]]:
    """A function returning the films to quote right now."""
    source = RatingsSource(config.letterboxd_user) if config.letterboxd_user else None

    def films() -> list[Film]:
        ratings = source.ratings() if source else []
        return films_to_show(config.favorites, ratings, config.top_films)

    return films


def card_maker(list_films: Callable[[], list[Film]], picker: CardPicker,
               check_s: float = FILMS_CHECK_S) -> Callable[[], Image.Image]:
    """picker.next_card, refreshing the picker's films every check_s seconds."""
    last_check = time.monotonic()

    def next_card() -> Image.Image:
        nonlocal last_check
        if time.monotonic() - last_check >= check_s:
            last_check = time.monotonic()
            films = list_films()
            if films:
                picker.set_films(films)
        return picker.next_card()

    return next_card


def main() -> None:
    config = load_config()
    display = make_display(config)
    list_films = film_lister(config)
    films = list_films()
    posters = poster_source(config.max_posters)
    if films:
        picker = CardPicker(films, QuoteSource(), poster_for=posters.poster_for)
        next_image = card_maker(list_films, picker)
    else:
        cards = sample_cards(posters.poster_for)
        next_image = lambda: next(cards)  # noqa: E731
    try:
        display.run(next_image, config.interval_minutes * 60)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
