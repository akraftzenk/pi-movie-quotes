"""Film posters from OMDb (omdbapi.com), cached in cache/posters/.

Finding the poster: look the film up by title and year; if OMDb has nothing for that year,
search by title and take a film from the year either side (festival vs. release year).
Films with no poster on OMDb are remembered in missing.json and asked about again after
MISSING_MAX_AGE_DAYS.

The cache holds at most max_posters posters. Before a new one is saved into a full cache,
the oldest (by download time) is deleted.

The API key is free (omdbapi.com/apikey.aspx, 1,000 requests a day). It is read from the
OMDB_API_KEY environment variable, or else from data/omdb_api_key.txt, which is gitignored
and copied to the Pi by deploy.ps1. With no key, cards are drawn without posters.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from PIL import Image, UnidentifiedImageError

from .models import Film

API_URL = "https://www.omdbapi.com/"
USER_AGENT = "pi-movie-quotes/0.1 (personal e-ink picture frame; python-requests)"
TIMEOUT_S = 20

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "cache" / "posters"
KEY_PATH = ROOT / "data" / "omdb_api_key.txt"
KEY_ENV = "OMDB_API_KEY"
MISSING_FILE = "missing.json"
MISSING_MAX_AGE_DAYS = 30

# After a failed lookup, wait before asking OMDb again, so an offline Pi or a bad key
# doesn't slow every card down or burn through the daily limit.
NETWORK_PAUSE_S = 15 * 60
KEY_PAUSE_S = 60 * 60


class PosterError(RuntimeError):
    """OMDb or the poster image couldn't be fetched."""


class PosterKeyError(PosterError):
    """OMDb refused the key: invalid, not yet activated, or over the daily limit."""


def load_api_key(path: Path = KEY_PATH) -> str:
    """The OMDb key from OMDB_API_KEY, else from data/omdb_api_key.txt; "" if neither."""
    key = os.environ.get(KEY_ENV, "").strip()
    if key:
        return key
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


class PosterSource:
    def __init__(self, api_key: str, max_posters: int, cache_dir: Path = CACHE_DIR,
                 session: requests.Session | None = None) -> None:
        if max_posters < 1:
            raise ValueError("max_posters must be 1 or more")
        self.api_key = api_key
        self.max_posters = max_posters
        self.cache_dir = cache_dir
        self._session = session
        self._paused_until = 0.0

    def poster_for(self, film: Film) -> Image.Image | None:
        """The film's poster: from the cache, else from OMDb (then cached). None if the
        film has no poster, there's no key, or OMDb can't be reached right now."""
        path = self.poster_path(film)
        cached = _open_image(path)
        if cached is not None:
            return cached
        if not self.api_key or time.monotonic() < self._paused_until or self._known_missing(film):
            return None
        try:
            image = self.fetch(film)
        except PosterKeyError as e:
            print(f"OMDb: {e}; no new posters for {KEY_PAUSE_S // 60} minutes", file=sys.stderr)
            self._paused_until = time.monotonic() + KEY_PAUSE_S
            return None
        except (PosterError, requests.RequestException, ValueError) as e:
            print(f"no poster for {film.title} this time: {e}", file=sys.stderr)
            self._paused_until = time.monotonic() + NETWORK_PAUSE_S
            return None
        if image is None:
            self._mark_missing(film)
            return None
        self._save(path, image)
        return image

    def fetch(self, film: Film) -> Image.Image | None:
        """Look the film up on OMDb and download its poster, ignoring the cache. None if
        OMDb has no poster for it."""
        url = self.find_poster_url(film)
        if url is None:
            return None
        response = self._get(url)
        try:
            with Image.open(io.BytesIO(response.content)) as image:
                return image.convert("RGB")
        except (UnidentifiedImageError, OSError) as e:
            raise PosterError(f"poster image unreadable: {e}") from e

    def find_poster_url(self, film: Film) -> str | None:
        """URL of the film's poster on OMDb, or None."""
        params = {"t": film.title, "type": "movie"}
        if film.year:
            params["y"] = film.year
        found = self._api(**params)
        if found is not None:
            return _poster_url(found)
        if not film.year:
            return None
        # No film of that title in that exact year: search, and allow a year either side.
        results = self._api(s=film.title, type="movie")
        for hit in (results or {}).get("Search", []):
            year = _year(hit.get("Year"))
            if year and abs(year - film.year) <= 1 and _same_title(hit.get("Title", ""), film.title):
                return _poster_url(hit)
        return None

    # --- OMDb -------------------------------------------------------------------

    def _api(self, **params: object) -> dict | None:
        """One OMDb call. None when OMDb finds nothing."""
        response = self._get(API_URL, params={"apikey": self.api_key, "r": "json", **params})
        try:
            data = response.json()
        except ValueError as e:
            raise PosterError(f"OMDb sent something that isn't JSON (HTTP {response.status_code})") from e
        if data.get("Response") == "True":
            return data
        error = data.get("Error", f"HTTP {response.status_code}")
        if "not found" in error.lower() or "too many results" in error.lower():
            return None
        if response.status_code == 401 or "key" in error.lower() or "limit" in error.lower():
            raise PosterKeyError(error)
        raise PosterError(f"OMDb: {error}")

    def _get(self, url: str, params: dict | None = None) -> requests.Response:
        if self._session is None:
            self._session = requests.Session()
            self._session.headers["User-Agent"] = USER_AGENT
        response = self._session.get(url, params=params, timeout=TIMEOUT_S)
        if url != API_URL:  # OMDb itself reports errors in the JSON, with any status
            response.raise_for_status()
        return response

    # --- cache ------------------------------------------------------------------

    def poster_path(self, film: Film) -> Path:
        return self.cache_dir / f"{_stem(film)}.jpg"

    def cached_posters(self) -> list[Path]:
        """Cached posters, oldest download first."""
        try:
            posters = [p for p in self.cache_dir.glob("*.jpg") if p.is_file()]
        except OSError:
            return []
        return sorted(posters, key=lambda p: p.stat().st_mtime)

    def _save(self, path: Path, image: Image.Image) -> None:
        """Save a new poster, first deleting the oldest ones if the cache is full."""
        path.parent.mkdir(parents=True, exist_ok=True)
        posters = [p for p in self.cached_posters() if p != path]
        for old in posters[:max(0, len(posters) - self.max_posters + 1)]:
            try:
                old.unlink()
            except OSError as e:
                print(f"couldn't remove old poster {old.name}: {e}", file=sys.stderr)
        tmp = path.with_suffix(".tmp")
        image.save(tmp, "JPEG", quality=90)
        tmp.replace(path)  # atomic, so a power cut never leaves half a file

    def _read_missing(self) -> dict[str, float]:
        try:
            data = json.loads((self.cache_dir / MISSING_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, (int, float))} if isinstance(data, dict) else {}

    def _known_missing(self, film: Film) -> bool:
        checked = self._read_missing().get(_stem(film))
        return checked is not None and time.time() - checked < MISSING_MAX_AGE_DAYS * 86400

    def _mark_missing(self, film: Film) -> None:
        now = time.time()
        missing = {k: v for k, v in self._read_missing().items()
                   if now - v < MISSING_MAX_AGE_DAYS * 86400}
        missing[_stem(film)] = now
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self.cache_dir / MISSING_FILE
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(missing, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(path)


def _stem(film: Film) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", film.title.lower()).strip("-")[:60] or "film"
    return f"{slug}-{film.year or 'unknown'}"


def _open_image(path: Path) -> Image.Image | None:
    try:
        with Image.open(path) as image:
            return image.convert("RGB")
    except (OSError, UnidentifiedImageError):
        return None


def _poster_url(data: dict) -> str | None:
    url = data.get("Poster", "")
    return url if url.startswith("http") else None  # "N/A" when there's no poster


def _year(text: object) -> int | None:
    match = re.match(r"\d{4}", str(text or ""))
    return int(match.group()) if match else None


def _same_title(a: str, b: str) -> bool:
    def norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("&", " and ")).strip()
    return norm(a) == norm(b)


def poster_source(max_posters: int) -> PosterSource:
    """A PosterSource with the saved key, saying once on stderr if there isn't one."""
    key = load_api_key()
    if not key:
        print(f"No OMDb key (set {KEY_ENV} or put it in data/{KEY_PATH.name}): "
              "cards are drawn without posters.", file=sys.stderr)
    return PosterSource(key, max_posters)


def main(argv: list[str] | None = None) -> None:
    """Fetch posters for films and show where they were cached.

        python -m moviequotes.posters                      # the favorites in config.toml
        python -m moviequotes.posters "Heat (1995)"         # one film
    """
    import argparse

    from .config import load_config, parse_film

    parser = argparse.ArgumentParser(prog="python -m moviequotes.posters", description=main.__doc__.split("\n")[0])
    parser.add_argument("films", nargs="*", help='"Title (Year)"; default: favorites in config.toml')
    args = parser.parse_args(argv)

    config = load_config()
    films = [parse_film(f) for f in args.films] or list(config.favorites)
    if not films:
        parser.error("no films given and no favorites in config.toml")
    source = poster_source(config.max_posters)
    if not source.api_key:
        sys.exit(1)
    for film in films:
        label = f"{film.title} ({film.year})" if film.year else film.title
        image = source.poster_for(film)
        if image is None:
            print(f"{label}: no poster")
        else:
            path = source.poster_path(film)
            print(f"{label}: {image.width}x{image.height}  {path.relative_to(ROOT)}")
    print(f"{len(source.cached_posters())} of at most {config.max_posters} posters cached")


if __name__ == "__main__":
    main()
