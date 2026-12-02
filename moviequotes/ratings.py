"""His Letterboxd ratings, and from them the top-rated films to quote.

Two sources, merged per film (title + year); the newest rating wins:

- data/ratings.csv from a Letterboxd export (Settings > Data > Export your data). It has
  every film he has rated. Re-export now and then: a rating changed or removed without a
  diary entry only shows up in a new export.
- His public RSS feed, letterboxd.com/<user>/rss/: his ~50 latest diary entries and reviews,
  each with its star rating. Fetched at most once a day. Every rated entry seen is kept in
  cache/ratings.json, so ratings logged after the export keep counting once they scroll off
  the feed. If the feed can't be reached, the cache is used as it is.

Films are ranked by rating; ties go to the more recently rated film.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from dataclasses import asdict, dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import lxml.etree
import requests

from .models import Film

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "ratings.csv"
CACHE_PATH = ROOT / "cache" / "ratings.json"
CACHE_VERSION = 1

FEED_URL = "https://letterboxd.com/{user}/rss/"
USER_AGENT = "pi-movie-quotes/0.1 (personal e-ink picture frame; python-requests)"
TIMEOUT_S = 20
FEED_MAX_AGE_S = 24 * 3600  # fetch the feed at most once a day

NS = {"letterboxd": "https://letterboxd.com"}


class RatingsError(RuntimeError):
    """The ratings export couldn't be read."""


@dataclass(frozen=True)
class Rating:
    title: str
    year: int | None
    stars: float   # 0.5–5.0 in half steps
    rated: str     # when it was rated: "2026-11-28" (export) or "2026-11-28T05:53:01Z" (feed)

    @property
    def key(self) -> tuple[str, int | None]:
        return film_key(self.title, self.year)

    def film(self) -> Film:
        return Film(self.title, self.year, self.stars)


def film_key(title: str, year: int | None) -> tuple[str, int | None]:
    return (" ".join(title.casefold().split()), year)


# --- public -------------------------------------------------------------------

class RatingsSource:
    def __init__(self, user: str, csv_path: Path = CSV_PATH, cache_path: Path = CACHE_PATH,
                 session: requests.Session | None = None) -> None:
        self.user = user
        self.csv_path = csv_path
        self.cache_path = cache_path
        self._session = session

    def ratings(self, refresh: bool = False) -> list[Rating]:
        """Every rated film, one Rating each: the export merged with the feed. The feed is
        fetched if the cached copy is over a day old (or refresh is True); if that fails,
        the cached copy is used and the failure is reported on stderr."""
        exported = self._read_csv()
        cache = self._read_cache()
        if refresh or time.time() - cache["fetched"] > FEED_MAX_AGE_S:
            try:
                fetched = self.fetch_feed()
            except (requests.RequestException, lxml.etree.XMLSyntaxError, ValueError) as e:
                print(f"Letterboxd feed unavailable, using cached ratings: {e}", file=sys.stderr)
            else:
                cache["ratings"] = merge(cache["ratings"], fetched)
                cache["fetched"] = time.time()
                self._write_cache(cache)
        return merge(exported, cache["ratings"])

    def fetch_feed(self) -> list[Rating]:
        """The rated films in his RSS feed right now, ignoring the cache."""
        if self._session is None:
            self._session = requests.Session()
            self._session.headers["User-Agent"] = USER_AGENT
        response = self._session.get(FEED_URL.format(user=self.user), timeout=TIMEOUT_S)
        response.raise_for_status()
        return parse_feed(response.content)

    # --- export -----------------------------------------------------------------

    def _read_csv(self) -> list[Rating]:
        if not self.csv_path.exists():
            return []
        try:
            return read_ratings_csv(self.csv_path)
        except (OSError, RatingsError) as e:
            print(f"ignoring {self.csv_path.name}: {e}", file=sys.stderr)
            return []

    # --- cache ------------------------------------------------------------------

    def _read_cache(self) -> dict:
        empty = {"version": CACHE_VERSION, "user": self.user, "fetched": 0.0, "ratings": []}
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if data.get("version") != CACHE_VERSION or data.get("user") != self.user:
                return empty
            data["ratings"] = [Rating(**r) for r in data.get("ratings", [])]
            data["fetched"] = float(data.get("fetched", 0))
            return data
        except (OSError, ValueError, TypeError):
            return empty

    def _write_cache(self, cache: dict) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        data = {**cache, "ratings": [asdict(r) for r in cache["ratings"]]}
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.cache_path)  # atomic, so a power cut never leaves half a file


def merge(*sources: list[Rating]) -> list[Rating]:
    """One Rating per film: the most recently rated. On the same day, the later source
    wins (pass the export first, then the feed). Within a source, the newest entry wins."""
    best: dict[tuple[str, int | None], tuple[str, int, Rating]] = {}
    for rank, source in enumerate(sources):
        for rating in source:
            # Compare dates across sources (the export has no times), full stamps within one.
            sort_key = (rating.rated[:10], rank, rating.rated)
            current = best.get(rating.key)
            if current is None or sort_key >= current[:3]:
                best[rating.key] = (*sort_key, rating)
    return [entry[-1] for entry in best.values()]


def top_films(ratings: list[Rating], n: int) -> list[Film]:
    """The n highest-rated films; among equal ratings, the more recently rated first."""
    ranked = sorted(ratings, key=lambda r: (r.stars, r.rated[:10]), reverse=True)
    return [r.film() for r in ranked[:n]]


def films_to_show(favorites: tuple[Film, ...] | list[Film], ratings: list[Rating], n: int) -> list[Film]:
    """His favorites (with their stars, if rated) plus his top n rated films, no repeats."""
    by_key = {r.key: r for r in ratings}
    films: dict[tuple[str, int | None], Film] = {}
    for fav in favorites:
        rated = by_key.get(film_key(fav.title, fav.year))
        films[film_key(fav.title, fav.year)] = rated.film() if rated else fav
    for film in top_films(ratings, n):
        films.setdefault(film_key(film.title, film.year), film)
    return list(films.values())


# --- parsing ------------------------------------------------------------------------

def read_ratings_csv(path: Path) -> list[Rating]:
    """ratings.csv from a Letterboxd export: Date, Name, Year, Letterboxd URI, Rating."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not {"Name", "Rating"} <= set(reader.fieldnames or ()):
            raise RatingsError("not a Letterboxd ratings.csv (needs Name and Rating columns)")
        ratings = []
        for row in reader:
            try:
                stars = float(row["Rating"])
            except (TypeError, ValueError):
                continue
            title = (row["Name"] or "").strip()
            if not title or not 0 < stars <= 5:
                continue
            ratings.append(Rating(title, _year(row.get("Year")), stars, (row.get("Date") or "").strip()))
    return ratings


_PARSER = lxml.etree.XMLParser(resolve_entities=False, no_network=True)


def parse_feed(xml: bytes) -> list[Rating]:
    """Rated films in a Letterboxd RSS feed, newest first. Lists and unrated entries are
    skipped."""
    root = lxml.etree.fromstring(xml, parser=_PARSER)
    ratings = []
    for item in root.iter("item"):
        title = (item.findtext("letterboxd:filmTitle", namespaces=NS) or "").strip()
        stars_text = item.findtext("letterboxd:memberRating", namespaces=NS)
        if not title or not stars_text:
            continue
        try:
            stars = float(stars_text)
        except ValueError:
            continue
        if not 0 < stars <= 5:
            continue
        year = _year(item.findtext("letterboxd:filmYear", namespaces=NS))
        ratings.append(Rating(title, year, stars, _feed_time(item)))
    return ratings


def _feed_time(item: lxml.etree._Element) -> str:
    """When the entry was logged, in UTC; falls back to the watched date."""
    try:
        logged = parsedate_to_datetime(item.findtext("pubDate") or "")
        return logged.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return (item.findtext("letterboxd:watchedDate", namespaces=NS) or "").strip()


def _year(text: str | None) -> int | None:
    try:
        return int(text) if text and text.strip() else None
    except ValueError:
        return None


# --- command line ---------------------------------------------------------------------

def main(argv: list[str] | None = None) -> None:
    """List his top-rated films from the export and the RSS feed.

        python -m moviequotes.ratings            # the top films
        python -m moviequotes.ratings --refresh  # fetch the feed even if fetched today
    """
    import argparse

    from .config import load_config

    parser = argparse.ArgumentParser(prog="python -m moviequotes.ratings", description=main.__doc__.split("\n")[0])
    parser.add_argument("--refresh", action="store_true", help="fetch the feed even if fetched today")
    args = parser.parse_args(argv)

    config = load_config()
    if not config.letterboxd_user:
        parser.error("set letterboxd_user in config.toml")
    source = RatingsSource(config.letterboxd_user)
    exported = len(source._read_csv()) if source.csv_path.exists() else None
    ratings = source.ratings(refresh=args.refresh)
    found = f"{exported} in {source.csv_path.name}" if exported is not None else f"no {source.csv_path.name}"
    print(f"{len(ratings)} rated films ({found}; the rest from his RSS feed)")
    for i, film in enumerate(top_films(ratings, config.top_films), 1):
        year = f" ({film.year})" if film.year else ""
        print(f"{i:4}. {_stars(film.rating)}  {film.title}{year}")


def _stars(stars: float | None) -> str:
    stars = stars or 0
    return ("★" * int(stars) + ("½" if stars % 1 else "")).ljust(6)


if __name__ == "__main__":
    main()
