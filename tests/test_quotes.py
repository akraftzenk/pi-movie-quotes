import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

from moviequotes import quotes
from moviequotes.models import Film
from moviequotes.quotes import QuoteSource, QuoteSourceError, extract_quotes, is_film_page

# Trimmed from a real Wikiquote film page (action=parse output).
PAGE_HTML = """
<div class="mw-content-ltr mw-parser-output" lang="en" dir="ltr">
<figure><figcaption>The Dude abides.</figcaption></figure>
<p>A 1998 film about an amiable slacker.</p>
<dl><dd><i>Directed by Joel Coen. Written by Joel Coen and Ethan Coen.</i></dd></dl>
<div class="mw-heading mw-heading2"><h2 id="The_Dude">The Dude</h2></div>
<ul>
<li>Well, sir, it's this rug I had. It really tied the room together.<sup class="reference">[1]</sup></li>
<li>[to the nihilists] Hey, look, pal! There never was any money!
<ul><li>Said in the parking lot.</li></ul></li>
<li>{In Script Only} Smokey, my friend. [pulls out a gun] You're entering a world of pain.</li>
</ul>
<div class="mw-heading mw-heading3"><h3 id="Bowling">Bowling</h3></div>
<ul><li>Line one<br>line two.</li></ul>
<div class="mw-heading mw-heading2"><h2 id="Dialogue">Dialogue</h2></div>
<figure><figcaption>Shut the fuck up, Donny!</figcaption></figure>
<dl>
<dd><b>The Dude</b>: Nobody calls me Lebowski.</dd>
<dd><b>Thug</b>: [pushes him] Your name's Lebowski.</dd>
<dd><b>Walter</b>: [silently nods]</dd>
</dl>
<hr width="50%">
<dl><dd><b>Donny</b>: What tied the room together, Dude?</dd></dl>
<dl><dd><b>The Dude</b>: My rug.</dd></dl>
<div class="mw-heading mw-heading2"><h2 id="Taglines">Taglines</h2></div>
<ul><li>Her life was in their hands. Now her toe is in the mail.</li></ul>
<div class="mw-heading mw-heading2"><h2 id="Quotes_about">Quotes about <i>The Big Lebowski</i></h2></div>
<ul><li>A critic said something.</li></ul>
<div class="mw-heading mw-heading2"><h2 id="Cast">Cast</h2></div>
<ul><li>Jeff Bridges — The Dude</li></ul>
</div>
"""


class ExtractTests(unittest.TestCase):
    def test_extracts_quotes_and_dialogue(self):
        self.assertEqual(extract_quotes(PAGE_HTML), [
            "Well, sir, it's this rug I had. It really tied the room together.",
            "Hey, look, pal! There never was any money!",
            "Smokey, my friend. You're entering a world of pain.",
            "Line one line two.",
            "The Dude: Nobody calls me Lebowski.\nThug: Your name's Lebowski.",
            "Donny: What tied the room together, Dude?\nThe Dude: My rug.",
        ])

    def test_old_style_headings(self):
        html = ("<div class='mw-parser-output'><h2><span class='mw-headline'>Rick</span></h2>"
                "<ul><li>Here's looking at you, kid.</li></ul>"
                "<h2><span class='mw-headline'>Cast</span></h2><ul><li>Bogart</li></ul></div>")
        self.assertEqual(extract_quotes(html), ["Here's looking at you, kid."])


class FilmPageTests(unittest.TestCase):
    def test_film_page_with_matching_year(self):
        self.assertTrue(is_film_page(["1998_American_films", "Cult_films"], 1998))

    def test_year_off_by_one_is_ok(self):
        self.assertTrue(is_film_page(["2019_films"], 2020))

    def test_wrong_year(self):
        self.assertFalse(is_film_page(["1986_films", "Remade_films"], 1995))

    def test_not_a_film(self):
        self.assertFalse(is_film_page(["Computer_networking"], None))

    def test_disambiguation(self):
        self.assertFalse(is_film_page(["Disambiguation_pages", "Films"], None))

    def test_no_year_categories_or_no_year(self):
        self.assertTrue(is_film_page(["Crime_films"], 1995))
        self.assertTrue(is_film_page(["1995_films"], None))


class FakeResponse:
    def __init__(self, data=None, status=200, headers=None):
        self._data, self.status_code, self.headers = data, status, headers or {}

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeWiki:
    """Stands in for requests.Session against a tiny Wikiquote."""

    def __init__(self, pages, search=(), redirects=None):
        self.pages = pages              # title -> list of categories
        self.search = list(search)
        self.redirects = redirects or {}
        self.calls = []
        self.fail = False
        self.queue = []                 # responses to return before normal handling

    def get(self, url, params, timeout):
        self.calls.append(params)
        if self.queue:
            return self.queue.pop(0)
        if self.fail:
            raise requests.ConnectionError("offline")
        if params["action"] == "parse":
            return FakeResponse({"parse": {"text": PAGE_HTML}})
        if params.get("list") == "search":
            return FakeResponse({"query": {"search": [{"title": t} for t in self.search]}})
        titles = params["titles"].split("|")
        redirects = [{"from": t, "to": self.redirects[t]} for t in titles if t in self.redirects]
        pages = []
        for t in {self.redirects.get(t, t) for t in titles}:
            if t in self.pages:
                pages.append({"title": t, "categories": [{"title": "Category:" + c} for c in self.pages[t]]})
            else:
                pages.append({"title": t, "missing": True})
        return FakeResponse({"query": {"redirects": redirects, "pages": pages}})


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        patcher = mock.patch.object(quotes, "REQUEST_GAP_S", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def source(self, wiki):
        return QuoteSource(cache_dir=self.cache, session=wiki)

    def test_tries_year_film_first(self):
        wiki = FakeWiki({"Heat (1995 film)": ["1995_films"], "Heat": ["Physics"]})
        self.assertEqual(self.source(wiki).find_page(Film("Heat", 1995)), "Heat (1995 film)")

    def test_skips_disambiguation_and_wrong_year(self):
        wiki = FakeWiki({
            "Heat (film)": ["Disambiguation_pages"],
            "Heat": ["1986_films"],
            "Heat (1995 film) extra": ["1995_films"],
        }, search=["Heat (1986 film)", "Heat (1995 film) extra"])
        self.assertEqual(self.source(wiki).find_page(Film("Heat", 1995)), "Heat (1995 film) extra")

    def test_follows_redirects(self):
        wiki = FakeWiki({"Dr. Strangelove": ["1964_films"]},
                        redirects={"Dr. Strangelove (film)": "Dr. Strangelove"})
        self.assertEqual(self.source(wiki).find_page(Film("Dr. Strangelove", 1964)), "Dr. Strangelove")

    def test_no_page(self):
        wiki = FakeWiki({})
        self.assertIsNone(self.source(wiki).find_page(Film("Perfect Days", 2023)))

    def test_caches_per_film(self):
        wiki = FakeWiki({"The Big Lebowski": ["1998_films"]})
        film = Film("The Big Lebowski", 1998)
        first = self.source(wiki).quotes_for(film)
        self.assertEqual(first.page, "The Big Lebowski")
        self.assertEqual(len(first.quotes), 6)
        calls = len(wiki.calls)
        again = self.source(wiki).quotes_for(film)  # a new source reads the file
        self.assertEqual(again, first)
        self.assertEqual(len(wiki.calls), calls)

    def test_caches_films_without_a_page(self):
        wiki = FakeWiki({})
        film = Film("Perfect Days", 2023)
        self.assertEqual(self.source(wiki).quotes_for(film).page, None)
        calls = len(wiki.calls)
        self.source(wiki).quotes_for(film)
        self.assertEqual(len(wiki.calls), calls)

    def test_stale_cache_is_used_when_offline(self):
        wiki = FakeWiki({"The Big Lebowski": ["1998_films"]})
        film = Film("The Big Lebowski", 1998)
        first = self.source(wiki).quotes_for(film)
        wiki.fail = True
        later = time.time() + (quotes.FOUND_MAX_AGE_DAYS + 1) * 86400
        with mock.patch.object(quotes.time, "time", return_value=later):
            self.assertEqual(self.source(wiki).quotes_for(film), first)

    def test_offline_without_cache_raises(self):
        wiki = FakeWiki({})
        wiki.fail = True
        with self.assertRaises(QuoteSourceError):
            self.source(wiki).quotes_for(Film("Heat", 1995))

    def test_ignores_cache_from_another_version(self):
        wiki = FakeWiki({"The Big Lebowski": ["1998_films"]})
        film = Film("The Big Lebowski", 1998)
        source = self.source(wiki)
        source.quotes_for(film)
        path = source._cache_path(film)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["version"] = -1
        path.write_text(json.dumps(data), encoding="utf-8")
        calls = len(wiki.calls)
        source.quotes_for(film)
        self.assertGreater(len(wiki.calls), calls)

    def test_retries_after_rate_limit(self):
        wiki = FakeWiki({"Heat (1995 film)": ["1995_films"]})
        wiki.queue = [FakeResponse(status=429, headers={"Retry-After": "0"})]
        with mock.patch.object(quotes.time, "sleep"):
            self.assertEqual(self.source(wiki).find_page(Film("Heat", 1995)), "Heat (1995 film)")


if __name__ == "__main__":
    unittest.main()
