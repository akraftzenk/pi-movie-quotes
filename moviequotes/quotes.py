"""Quotes for a film from Wikiquote, cached per film in cache/quotes/.

Finding the page: try "Title (Year film)", then "Title (film)", then "Title", then a search.
A page only counts if it is a film page (a "... films" category) from the right year, give
or take one (festival vs. release year), so "Network" doesn't land on the page about networks.

Reading the page: every bulleted quote and every Dialogue exchange, from all sections except
taglines, cast, links and quotes *about* the film. Stage directions in [brackets] and notes
nested under a quote are dropped; dialogue keeps one "Name: line" per line, which the
renderer lays out as separate lines.

Talks to the MediaWiki API directly (requests + lxml) rather than through the `wikiquote`
package, which skips Dialogue sections and keeps stage directions.
"""

from __future__ import annotations

import copy
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

import lxml.html
import requests

from .models import Film

API_URL = "https://en.wikiquote.org/w/api.php"
USER_AGENT = "pi-movie-quotes/0.1 (personal e-ink picture frame; python-requests)"
TIMEOUT_S = 20

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "quotes"
CACHE_VERSION = 1             # bump when parsing changes, so old caches are refetched
FOUND_MAX_AGE_DAYS = 90       # refresh found pages now and then (people add quotes)
NOT_FOUND_MAX_AGE_DAYS = 30   # and retry films with no page, in case one is written

# Sections whose heading starts with one of these hold no lines from the film.
SKIP_SECTIONS = (
    "tagline", "cast", "voice cast", "crew", "external link", "see also", "quotes about",
    "about ", "reference", "notes", "sources", "soundtrack", "trailer", "awards",
)

SEARCH_RESULTS = 8

# Be polite: Wikimedia rate-limits bursts. One request per second is plenty, since results
# are cached for months.
REQUEST_GAP_S = 1.0
MAX_RETRIES = 3
MAX_RETRY_WAIT_S = 60


class QuoteSourceError(RuntimeError):
    """Wikiquote couldn't be reached (and there was no cache to fall back on)."""


@dataclass(frozen=True)
class FilmQuotes:
    page: str | None    # Wikiquote page title, or None if the film has no page
    quotes: list[str]   # every quote on the page; length filtering happens when picking


# --- public -------------------------------------------------------------------

class QuoteSource:
    def __init__(self, cache_dir: Path = CACHE_DIR, session: requests.Session | None = None) -> None:
        self.cache_dir = cache_dir
        self._session = session
        self._last_request = float("-inf")

    def quotes_for(self, film: Film, refresh: bool = False) -> FilmQuotes:
        """The film's quotes: from the cache if it is fresh (and refresh is False), else
        from Wikiquote. If Wikiquote can't be reached, a stale cache is used; with no cache
        at all, raises QuoteSourceError."""
        cached = self._read_cache(film)
        if cached is not None and not refresh and not _is_stale(cached):
            return _from_cache(cached)
        try:
            result = self.fetch(film)
        except (requests.RequestException, ValueError, KeyError) as e:
            if cached is not None:
                return _from_cache(cached)
            raise QuoteSourceError(f"couldn't get quotes for {film.title}: {e}") from e
        self._write_cache(film, result)
        return result

    def fetch(self, film: Film) -> FilmQuotes:
        """Look the film up on Wikiquote now, ignoring the cache."""
        page = self.find_page(film)
        if page is None:
            return FilmQuotes(None, [])
        return FilmQuotes(page, extract_quotes(self._page_html(page)))

    def find_page(self, film: Film) -> str | None:
        """Title of the film's Wikiquote page, or None."""
        candidates = []
        if film.year:
            candidates.append(f"{film.title} ({film.year} film)")
        candidates += [f"{film.title} (film)", film.title]
        page = self._first_film_page(film, candidates)
        if page:
            return page
        found = self._api(action="query", list="search", srsearch=f"{film.title} film",
                          srnamespace=0, srlimit=SEARCH_RESULTS)
        titles = [hit["title"] for hit in found["query"]["search"]]
        return self._first_film_page(film, titles) if titles else None

    # --- Wikiquote API ----------------------------------------------------------

    def _api(self, **params: object) -> dict:
        """One API call, spaced at least REQUEST_GAP_S after the last, retrying after a
        429 (rate limited) as long as the server's Retry-After is short."""
        if self._session is None:
            self._session = requests.Session()
            self._session.headers["User-Agent"] = USER_AGENT
        params = {"format": "json", "formatversion": 2, "maxlag": 5, **params}
        for attempt in range(MAX_RETRIES + 1):
            wait = self._last_request + REQUEST_GAP_S - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
            response = self._session.get(API_URL, params=params, timeout=TIMEOUT_S)
            if response.status_code not in (429, 503) or attempt == MAX_RETRIES:
                break
            delay = _retry_after(response, default=2.0 * 2 ** attempt)
            if delay > MAX_RETRY_WAIT_S:
                break
            time.sleep(delay)
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            raise ValueError(f"Wikiquote API error: {data['error'].get('info', data['error'])}")
        return data

    def _first_film_page(self, film: Film, titles: list[str]) -> str | None:
        """The first of titles (following redirects) that is a page about this film."""
        data = self._api(action="query", titles="|".join(titles), redirects=1,
                         prop="categories", cllimit="max")
        query = data.get("query", {})
        renamed = {r["from"]: r["to"] for r in query.get("normalized", []) + query.get("redirects", [])}
        pages = {p["title"]: p for p in query.get("pages", [])}
        for title in titles:
            while title in renamed and renamed[title] != title:
                title = renamed[title]
            page = pages.get(title)
            if page is None or page.get("missing") or page.get("invalid"):
                continue
            categories = [c["title"].removeprefix("Category:") for c in page.get("categories", [])]
            if is_film_page(categories, film.year):
                return page["title"]
        return None

    def _page_html(self, title: str) -> str:
        data = self._api(action="parse", page=title, prop="text", redirects=1,
                         disableeditsection=1, disablelimitreport=1, disabletoc=1)
        return data["parse"]["text"]

    # --- cache ------------------------------------------------------------------

    def _cache_path(self, film: Film) -> Path:
        slug = re.sub(r"[^a-z0-9]+", "-", film.title.lower()).strip("-")[:60] or "film"
        return self.cache_dir / f"{slug}-{film.year or 'unknown'}.json"

    def _read_cache(self, film: Film) -> dict | None:
        path = self._cache_path(film)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if data.get("version") != CACHE_VERSION or data.get("title") != film.title:
            return None
        return data

    def _write_cache(self, film: Film, result: FilmQuotes) -> None:
        path = self._cache_path(film)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": CACHE_VERSION,
            "title": film.title,
            "year": film.year,
            "fetched": time.time(),
            "page": result.page,
            "quotes": result.quotes,
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)  # atomic, so a power cut never leaves half a file


def _retry_after(response: requests.Response, default: float) -> float:
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (KeyError, ValueError):
        return default


def _is_stale(cached: dict) -> bool:
    max_days = FOUND_MAX_AGE_DAYS if cached.get("page") else NOT_FOUND_MAX_AGE_DAYS
    return time.time() - cached.get("fetched", 0) > max_days * 86400


def _from_cache(cached: dict) -> FilmQuotes:
    return FilmQuotes(cached.get("page"), list(cached.get("quotes", [])))


# --- page checks ----------------------------------------------------------------

_YEAR_CATEGORY = re.compile(r"^(\d{4})[ _].*films$")


def is_film_page(categories: list[str], year: int | None) -> bool:
    """True for a film page (not a disambiguation page) whose year categories, if any,
    are within a year of the film's."""
    if any("isambiguation" in c for c in categories):
        return False
    if not any(c.lower().endswith("films") for c in categories):
        return False
    if year is None:
        return True
    years = {int(m.group(1)) for c in categories if (m := _YEAR_CATEGORY.match(c))}
    return not years or any(abs(y - year) <= 1 for y in years)


# --- quote extraction -------------------------------------------------------------

_BRACKETS = re.compile(r"\[[^\[\]]*\]|\{[^{}]*\}")  # [stage directions], {editor notes}
_SPACES = re.compile(r"[ \t ]+")


def extract_quotes(html: str) -> list[str]:
    """All quotes on a film page, in page order. Bulleted items become one quote each;
    each run of dialogue (between rules or headings) becomes one quote with a line per
    speaker."""
    root = lxml.html.fragment_fromstring(html, create_parent="div")
    found = root.xpath(".//div[contains(concat(' ', @class, ' '), ' mw-parser-output ')]")
    body = found[0] if found else root

    quotes: list[str] = []
    dialogue: list[str] = []
    skipping = True  # the lead (summary, "Directed by ...") comes before the first heading

    def end_dialogue() -> None:
        if dialogue:
            quotes.append("\n".join(dialogue))
            dialogue.clear()

    for el in body:
        heading = _heading_text(el)
        if heading is not None:
            end_dialogue()
            if _heading_level(el) <= 2:
                skipping = heading.lower().startswith(SKIP_SECTIONS)
            continue
        if skipping:
            continue
        if el.tag == "hr":
            end_dialogue()
        elif el.tag == "ul":
            end_dialogue()
            for li in el.findall("li"):
                text = _clean(_text_of(li), keep_lines=False)
                if text:
                    quotes.append(text)
        elif el.tag == "dl":
            for dd in el.iter("dd"):
                if dd.find("dl") is not None:  # nested indent: read the inner lines instead
                    continue
                line = _clean(_text_of(dd), keep_lines=False)
                if line and not _is_bare_name(line):
                    dialogue.append(line)
    end_dialogue()
    return quotes


def _heading_level(el: lxml.html.HtmlElement) -> int:
    tag = el.tag if el.tag in ("h1", "h2", "h3", "h4", "h5", "h6") else el.find("*").tag
    return int(tag[1])


def _heading_text(el: lxml.html.HtmlElement) -> str | None:
    """Heading text if el is a section heading (bare <hN> or MediaWiki's wrapper div)."""
    if el.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        h = el
    elif el.tag == "div" and "mw-heading" in (el.get("class") or ""):
        h = el.find("*")
        if h is None or h.tag not in ("h1", "h2", "h3", "h4", "h5", "h6"):
            return None
    else:
        return None
    return " ".join(h.text_content().split())


def _text_of(el: lxml.html.HtmlElement) -> str:
    """Text of a list item without its nested notes, footnote marks or images."""
    el = copy.deepcopy(el)
    for junk in el.xpath(".//ul | .//ol | .//dl | .//sup | .//figure | .//style"
                         " | .//*[contains(@class, 'mw-editsection')]"):
        junk.drop_tree()
    for br in el.iter("br"):
        br.tail = "\n" + (br.tail or "")
    return el.text_content()


def _clean(text: str, keep_lines: bool) -> str:
    while _BRACKETS.search(text):  # innermost first, for nested ones
        text = _BRACKETS.sub(" ", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.splitlines()]
    text = ("\n" if keep_lines else " ").join(line for line in lines if line)
    text = re.sub(r" +([,.!?;:…])", r"\1", text)  # "man , " left by a removed direction
    text = re.sub(r"^[,;:—\- ]+", "", text)       # leading punctuation, likewise
    return re.sub(r" {2,}", " ", text).strip()


def _is_bare_name(line: str) -> bool:
    """A speaker label whose line was all stage direction, e.g. "Walter:"."""
    return line.endswith(":") and len(line) < 40


# --- command line ---------------------------------------------------------------------

def main(argv: list[str] | None = None) -> None:
    """Show what Wikiquote has for films, and fill the cache.

        python -m moviequotes.quotes                          # the favorites in config.toml
        python -m moviequotes.quotes "The Big Lebowski (1998)" # one film, quotes listed
        python -m moviequotes.quotes --refresh ...             # ignore the cache
    """
    import argparse

    from .config import load_config, parse_film
    from .renderer import quote_length_ok

    parser = argparse.ArgumentParser(prog="python -m moviequotes.quotes", description=main.__doc__.split("\n")[0])
    parser.add_argument("films", nargs="*", help='"Title (Year)"; default: favorites in config.toml')
    parser.add_argument("--refresh", action="store_true", help="fetch again even if cached")
    args = parser.parse_args(argv)

    films = [parse_film(f) for f in args.films] or list(load_config().favorites)
    if not films:
        parser.error("no films given and no favorites in config.toml")
    source = QuoteSource()
    for film in films:
        label = f"{film.title} ({film.year})" if film.year else film.title
        try:
            result = source.quotes_for(film, refresh=args.refresh)
        except QuoteSourceError as e:
            print(f"{label}: ERROR {e}")
            continue
        usable = [q for q in result.quotes if quote_length_ok(q)]
        page = f'"{result.page}"' if result.page else "no Wikiquote page"
        print(f"{label}: {page}, {len(usable)} usable of {len(result.quotes)} quotes")
        if args.films:
            for quote in usable:
                print("  - " + quote.replace("\n", "\n    "))


if __name__ == "__main__":
    main()
