"""Picks the next card: which film, which of its quotes, and renders it.

Films come round in shuffled rounds, so each one appears once per round and never twice in
a row. Within a film, quotes aren't repeated until all its usable quotes have been shown.
A film whose quotes can't be fetched, or that has none that fit, is skipped this time.
"""

from __future__ import annotations

import random
import sys
from collections.abc import Callable, Sequence

from PIL import Image

from .models import Film
from .quotes import QuoteSource, QuoteSourceError
from .renderer import QuoteDoesNotFit, quote_length_ok, render


class NoQuotes(RuntimeError):
    """None of the films has a quote that can be shown."""


class CardPicker:
    def __init__(self, films: Sequence[Film], source: QuoteSource,
                 poster_for: Callable[[Film], Image.Image | None] = lambda film: None,
                 rng: random.Random | None = None) -> None:
        self.source = source
        self.poster_for = poster_for
        self.rng = rng or random.Random()
        self._round: list[Film] = []
        self._last_film: Film | None = None
        self._shown: dict[tuple[str, int | None], set[str]] = {}  # by title and year
        self._unfit: set[str] = set()  # quotes the renderer couldn't fit
        self.set_films(films)

    def set_films(self, films: Sequence[Film]) -> None:
        """Switch to a new film list (his ratings changed). Films dropped from the list
        leave the current round; new ones join from the next round."""
        if not films:
            raise ValueError("no films to pick from")
        self.films = list(films)
        keep = set(self.films)
        self._round = [film for film in self._round if film in keep]

    def next_card(self) -> Image.Image:
        # The rest of this round plus a whole new one, so every film gets a try even when
        # the only one with quotes is the one just shown.
        for _ in range(len(self._round) + len(self.films)):
            film = self._next_film()
            image = self._card_for(film)
            if image is not None:
                return image
        raise NoQuotes("none of the films has a quote that fits the card")

    def _next_film(self) -> Film:
        if not self._round:
            self._round = self.films[:]
            self.rng.shuffle(self._round)
            if len(self._round) > 1 and self._round[-1] == self._last_film:
                self._round[0], self._round[-1] = self._round[-1], self._round[0]
        film = self._round.pop()
        self._last_film = film
        return film

    def _card_for(self, film: Film) -> Image.Image | None:
        try:
            quotes = self.source.quotes_for(film).quotes
        except QuoteSourceError as e:
            print(f"skipping {film.title}: {e}", file=sys.stderr)
            return None
        usable = [q for q in dict.fromkeys(quotes) if quote_length_ok(q) and q not in self._unfit]
        if not usable:
            return None
        shown = self._shown.setdefault((film.title, film.year), set())
        fresh = [q for q in usable if q not in shown] or usable
        if len(fresh) == len(usable):
            shown.clear()  # every quote has had its turn; start over
        poster = None
        self.rng.shuffle(fresh)
        for quote in fresh:
            if poster is None:
                poster = self.poster_for(film) or False
            try:
                image = render(quote, film, poster or None)
            except QuoteDoesNotFit:
                self._unfit.add(quote)
                continue
            shown.add(quote)
            return image
        return None
