"""Settings from config.toml at the repo root. Missing file or keys fall back to defaults."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from .models import Film

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.toml"
DISPLAYS = ("preview", "inky")


@dataclass(frozen=True)
class Config:
    display: str = "preview"       # "preview" on Windows, "inky" on the Pi
    interval_minutes: float = 5.0  # time between quotes
    flash: bool = True             # preview only: mimic the e-ink refresh flash
    favorites: tuple[Film, ...] = ()  # always quoted, written "Title (Year)" in the file
    letterboxd_user: str = ""      # whose ratings pick the films; "" = favorites only
    top_films: int = 100           # how many of his highest-rated films to quote
    max_posters: int = 150         # posters kept in cache/posters/; the oldest goes first

    def __post_init__(self) -> None:
        if not isinstance(self.letterboxd_user, str) or not re.fullmatch(r"[A-Za-z0-9_]*", self.letterboxd_user):
            raise ValueError('letterboxd_user must be a Letterboxd username like "kraftmac24"')
        if isinstance(self.top_films, bool) or not isinstance(self.top_films, int) or self.top_films < 1:
            raise ValueError("top_films must be a whole number, 1 or more")
        if isinstance(self.max_posters, bool) or not isinstance(self.max_posters, int) or self.max_posters < 1:
            raise ValueError("max_posters must be a whole number, 1 or more")
        if not isinstance(self.favorites, (list, tuple)):
            raise ValueError('favorites must be a list like ["The Big Lebowski (1998)"]')
        object.__setattr__(self, "favorites", tuple(
            film if isinstance(film, Film) else parse_film(film) for film in self.favorites
        ))
        if self.display not in DISPLAYS:
            raise ValueError(f"display must be one of {DISPLAYS}, not {self.display!r}")
        if isinstance(self.interval_minutes, bool) or not isinstance(self.interval_minutes, (int, float)):
            raise ValueError("interval_minutes must be a number")
        if self.interval_minutes <= 0:
            raise ValueError("interval_minutes must be greater than 0")
        if not isinstance(self.flash, bool):
            raise ValueError("flash must be true or false")


def parse_film(text: object) -> Film:
    """ "The Big Lebowski (1998)" -> Film("The Big Lebowski", 1998). The year is optional
    but helps find the right Wikiquote page."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f'each favorite must be a "Title (Year)" string, not {text!r}')
    match = re.fullmatch(r"(.*\S)\s*\((\d{4})\)", text.strip())
    if match:
        return Film(match.group(1), int(match.group(2)))
    return Film(text.strip())


def load_config(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    with path.open("rb") as f:
        data = tomllib.load(f)
    unknown = set(data) - {field.name for field in fields(Config)}
    if unknown:
        raise ValueError(f"unknown setting(s) in {path.name}: {', '.join(sorted(unknown))}")
    return Config(**data)
