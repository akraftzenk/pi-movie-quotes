import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import requests
from PIL import Image

from moviequotes import posters
from moviequotes.models import Film
from moviequotes.posters import API_URL, PosterSource, load_api_key

HEAT = Film("Heat", 1995)


def jpeg_bytes(color=(200, 30, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (30, 45), color).save(buf, "JPEG")
    return buf.getvalue()


class FakeResponse:
    def __init__(self, data=None, status=200, content=b""):
        self._data, self.status_code, self.content = data, status, content

    def json(self):
        if self._data is None:
            raise ValueError("not JSON")
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeOmdb:
    """Stands in for requests.Session against a tiny OMDb. films: (title, year) -> poster URL
    or "N/A"."""

    def __init__(self, films):
        self.films = films
        self.calls = []
        self.error = None        # (status, message) to answer every API call with
        self.offline = False

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if self.offline:
            raise requests.ConnectionError("offline")
        if url != API_URL:
            return FakeResponse(content=jpeg_bytes())
        if self.error:
            status, message = self.error
            return FakeResponse({"Response": "False", "Error": message}, status)
        if "t" in params:
            for (title, year), poster in self.films.items():
                if title == params["t"] and ("y" not in params or year == params["y"]):
                    return FakeResponse({"Response": "True", "Title": title, "Year": str(year), "Poster": poster})
            return FakeResponse({"Response": "False", "Error": "Movie not found!"})
        hits = [{"Title": t, "Year": str(y), "Poster": p} for (t, y), p in self.films.items()
                if params["s"].lower() in t.lower()]
        if not hits:
            return FakeResponse({"Response": "False", "Error": "Movie not found!"})
        return FakeResponse({"Response": "True", "Search": hits})

    def api_calls(self):
        return [params for url, params in self.calls if url == API_URL]


class PosterTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def source(self, films, max_posters=10, key="testkey"):
        omdb = FakeOmdb(films)
        return PosterSource(key, max_posters, cache_dir=self.dir, session=omdb), omdb


class LookupTests(PosterTestCase):
    def test_fetches_and_caches(self):
        source, omdb = self.source({("Heat", 1995): "https://img/heat.jpg"})
        image = source.poster_for(HEAT)
        self.assertEqual(image.size, (30, 45))
        self.assertTrue((self.dir / "heat-1995.jpg").exists())
        self.assertEqual(omdb.api_calls()[0], {"apikey": "testkey", "r": "json", "t": "Heat",
                                               "type": "movie", "y": 1995})
        calls = len(omdb.calls)
        self.assertIsNotNone(source.poster_for(HEAT))
        self.assertEqual(len(omdb.calls), calls)  # second time from the cache

    def test_year_either_side_via_search(self):
        source, omdb = self.source({("Heat", 1996): "https://img/heat.jpg",
                                    ("Heat", 1986): "https://img/other.jpg"})
        self.assertIsNotNone(source.poster_for(HEAT))
        self.assertEqual(omdb.calls[-1][0], "https://img/heat.jpg")

    def test_search_ignores_other_years_and_titles(self):
        source, omdb = self.source({("Heat", 1986): "https://img/a.jpg",
                                    ("Heat Wave", 1995): "https://img/b.jpg"})
        self.assertIsNone(source.poster_for(HEAT))
        self.assertTrue(all(url == API_URL for url, _ in omdb.calls))

    def test_no_poster_is_remembered(self):
        source, omdb = self.source({("Heat", 1995): "N/A"})
        self.assertIsNone(source.poster_for(HEAT))
        calls = len(omdb.calls)
        self.assertIsNone(source.poster_for(HEAT))
        self.assertEqual(len(omdb.calls), calls)
        self.assertIn("heat-1995", json.loads((self.dir / "missing.json").read_text()))

    def test_missing_is_retried_after_a_month(self):
        self.dir.joinpath("missing.json").write_text(json.dumps({"heat-1995": time.time() - 31 * 86400}))
        source, _ = self.source({("Heat", 1995): "https://img/heat.jpg"})
        self.assertIsNotNone(source.poster_for(HEAT))

    def test_no_key_means_no_requests(self):
        source, omdb = self.source({("Heat", 1995): "https://img/heat.jpg"}, key="")
        self.assertIsNone(source.poster_for(HEAT))
        self.assertEqual(omdb.calls, [])

    def test_bad_key_pauses_lookups(self):
        source, omdb = self.source({("Heat", 1995): "https://img/heat.jpg"})
        omdb.error = (401, "Invalid API key!")
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertIsNone(source.poster_for(HEAT))
        calls = len(omdb.calls)
        self.assertIsNone(source.poster_for(Film("Ronin", 1998)))
        self.assertEqual(len(omdb.calls), calls)
        self.assertFalse((self.dir / "missing.json").exists())  # not taken as "no poster"

    def test_offline_returns_none_and_pauses(self):
        source, omdb = self.source({("Heat", 1995): "https://img/heat.jpg"})
        omdb.offline = True
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertIsNone(source.poster_for(HEAT))
        self.assertEqual(len(omdb.calls), 1)
        omdb.offline = False
        self.assertIsNone(source.poster_for(HEAT))  # still paused
        self.assertEqual(len(omdb.calls), 1)
        self.assertFalse((self.dir / "missing.json").exists())

    def test_cached_poster_used_offline(self):
        source, omdb = self.source({("Heat", 1995): "https://img/heat.jpg"})
        source.poster_for(HEAT)
        omdb.offline = True
        self.assertIsNotNone(source.poster_for(HEAT))


class EvictionTests(PosterTestCase):
    def films(self, n):
        return {(f"Film {i}", 2000 + i): f"https://img/{i}.jpg" for i in range(n)}

    def age(self, name, seconds_ago):
        t = time.time() - seconds_ago
        os.utime(self.dir / name, (t, t))

    def test_keeps_at_most_max_posters_dropping_the_oldest(self):
        films = self.films(4)
        source, _ = self.source(films, max_posters=3)
        for i, (title, year) in enumerate(list(films)[:3]):
            source.poster_for(Film(title, year))
            self.age(f"film-{i}-{year}.jpg", 100 - i)  # film 0 oldest
        source.poster_for(Film("Film 3", 2003))
        names = sorted(p.name for p in self.dir.glob("*.jpg"))
        self.assertEqual(names, ["film-1-2001.jpg", "film-2-2002.jpg", "film-3-2003.jpg"])

    def test_reading_a_poster_does_not_make_it_newer(self):
        films = self.films(3)
        source, _ = self.source(films, max_posters=2)
        source.poster_for(Film("Film 0", 2000))
        self.age("film-0-2000.jpg", 100)
        source.poster_for(Film("Film 1", 2001))
        self.age("film-1-2001.jpg", 50)
        source.poster_for(Film("Film 0", 2000))  # shown again, from the cache
        source.poster_for(Film("Film 2", 2002))
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.jpg")),
                         ["film-1-2001.jpg", "film-2-2002.jpg"])

    def test_shrinks_an_over_full_cache(self):
        for i in range(5):
            (self.dir / f"old-{i}.jpg").write_bytes(jpeg_bytes())
            self.age(f"old-{i}.jpg", 100 - i)
        source, _ = self.source(self.films(1), max_posters=2)
        source.poster_for(Film("Film 0", 2000))
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.jpg")), ["film-0-2000.jpg", "old-4.jpg"])

    def test_max_posters_must_be_positive(self):
        with self.assertRaises(ValueError):
            PosterSource("k", 0, cache_dir=self.dir)


class KeyTests(unittest.TestCase):
    def test_env_wins_then_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "omdb_api_key.txt"
            path.write_text("  filekey\n")
            with mock.patch.dict(os.environ, {posters.KEY_ENV: "envkey"}):
                self.assertEqual(load_api_key(path), "envkey")
            with mock.patch.dict(os.environ, {posters.KEY_ENV: ""}):
                self.assertEqual(load_api_key(path), "filekey")
                self.assertEqual(load_api_key(Path(tmp) / "none.txt"), "")


if __name__ == "__main__":
    unittest.main()
