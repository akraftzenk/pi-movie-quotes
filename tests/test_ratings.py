import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import requests

from moviequotes import ratings
from moviequotes.app import card_maker
from moviequotes.models import Film
from moviequotes.ratings import (Rating, RatingsError, RatingsSource, films_to_show, merge,
                                 parse_feed, read_ratings_csv, top_films)

# Trimmed from a real Letterboxd RSS feed: a rewatch, a review, the same film rated twice,
# an unrated diary entry and a list.
FEED = b"""<?xml version='1.0' encoding='utf-8'?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/elements/1.1/"
     xmlns:letterboxd="https://letterboxd.com" xmlns:tmdb="https://themoviedb.org">
<channel>
<title>Letterboxd - Kraftmac24</title>
<item> <title>Project Hail Mary, 2026 - \xe2\x98\x85\xe2\x98\x85\xe2\x98\x85\xe2\x98\x85\xc2\xbd</title>
 <guid isPermaLink="false">letterboxd-watch-1607525297</guid>
 <pubDate>Sun, 29 Nov 2026 15:59:07 +1300</pubDate>
 <letterboxd:watchedDate>2026-11-28</letterboxd:watchedDate> <letterboxd:rewatch>Yes</letterboxd:rewatch>
 <letterboxd:filmTitle>Project Hail Mary</letterboxd:filmTitle> <letterboxd:filmYear>2026</letterboxd:filmYear>
 <letterboxd:memberRating>4.5</letterboxd:memberRating> <tmdb:movieId>687163</tmdb:movieId> </item>
<item> <title>You Can See Everything, 2026 - \xe2\x98\x85\xe2\x98\x85\xe2\x98\x85\xe2\x98\x85\xc2\xbd</title>
 <guid isPermaLink="false">letterboxd-review-1</guid>
 <pubDate>Mon, 16 Nov 2026 10:00:00 +1300</pubDate>
 <letterboxd:watchedDate>2026-11-16</letterboxd:watchedDate>
 <letterboxd:filmTitle>You Can See Everything</letterboxd:filmTitle> <letterboxd:filmYear>2026</letterboxd:filmYear>
 <letterboxd:memberRating>4.5</letterboxd:memberRating> </item>
<item> <title>Drake &amp; Josh Go Hollywood, 2006</title>
 <guid isPermaLink="false">letterboxd-watch-2</guid>
 <pubDate>Sun, 15 Nov 2026 10:00:00 +1300</pubDate>
 <letterboxd:filmTitle>Drake &amp; Josh Go Hollywood</letterboxd:filmTitle> <letterboxd:filmYear>2006</letterboxd:filmYear> </item>
<item> <title>You Can See Everything, 2026 - \xe2\x98\x85\xe2\x98\x85\xe2\x98\x85\xe2\x98\x85\xe2\x98\x85</title>
 <guid isPermaLink="false">letterboxd-review-3</guid>
 <pubDate>Mon, 19 Oct 2026 10:00:00 +1300</pubDate>
 <letterboxd:filmTitle>You Can See Everything</letterboxd:filmTitle> <letterboxd:filmYear>2026</letterboxd:filmYear>
 <letterboxd:memberRating>5.0</letterboxd:memberRating> </item>
<item> <title>Personal Favorites Ranked</title>
 <link>https://letterboxd.com/kraftmac24/list/personal-favorites-ranked/</link>
 <guid isPermaLink="false">letterboxd-list-4</guid>
 <pubDate>Mon, 12 Oct 2026 10:00:00 +1300</pubDate> </item>
</channel>
</rss>
"""

CSV = """Date,Name,Year,Letterboxd URI,Rating
2024-03-01,The Godfather,1972,https://boxd.it/2aHi,5
2024-03-02,Heat,1995,https://boxd.it/2bg8,4.5
2024-03-03,You Can See Everything,2026,https://boxd.it/x1,3
2026-11-28,Project Hail Mary,2026,https://boxd.it/x2,4
2024-03-04,Jennifer's Body,2009,https://boxd.it/x3,1.5
2024-03-05,Unrated Film,2001,https://boxd.it/x4,
"""


class FakeResponse:
    def __init__(self, content=b"", status=200):
        self.content, self.status_code = content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeLetterboxd:
    def __init__(self, feed=FEED):
        self.feed = feed
        self.calls = []
        self.fail = False

    def get(self, url, timeout):
        self.calls.append(url)
        if self.fail:
            raise requests.ConnectionError("offline")
        return FakeResponse(self.feed)


class ParseTests(unittest.TestCase):
    def test_parses_rated_films_and_skips_lists_and_unrated(self):
        self.assertEqual(parse_feed(FEED), [
            Rating("Project Hail Mary", 2026, 4.5, "2026-11-29T02:59:07Z"),
            Rating("You Can See Everything", 2026, 4.5, "2026-11-15T21:00:00Z"),
            Rating("You Can See Everything", 2026, 5.0, "2026-10-18T21:00:00Z"),
        ])

    def test_reads_export_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings.csv"
            path.write_text("﻿" + CSV, encoding="utf-8")
            rows = read_ratings_csv(path)
        self.assertEqual(rows[0], Rating("The Godfather", 1972, 5.0, "2024-03-01"))
        self.assertEqual(len(rows), 5)  # the unrated row is skipped

    def test_rejects_other_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings.csv"
            path.write_text("a,b\n1,2\n", encoding="utf-8")
            with self.assertRaises(RatingsError):
                read_ratings_csv(path)


class MergeTests(unittest.TestCase):
    def test_newest_rating_wins(self):
        old = [Rating("Heat", 1995, 4.0, "2024-01-01")]
        new = [Rating("heat", 1995, 5.0, "2026-01-01T00:00:00Z")]
        self.assertEqual(merge(old, new), new)
        self.assertEqual(merge(new, old), new)

    def test_same_day_goes_to_later_source(self):
        export = [Rating("Heat", 1995, 4.0, "2026-01-01")]
        feed = [Rating("Heat", 1995, 4.5, "2026-01-01T08:00:00Z")]
        self.assertEqual(merge(export, feed), feed)

    def test_same_title_different_year_are_different_films(self):
        a, b = Rating("Dune", 1984, 2.5, "2026-01-01"), Rating("Dune", 2021, 4.5, "2026-01-01")
        self.assertEqual(len(merge([a, b])), 2)

    def test_top_films_breaks_ties_by_most_recent(self):
        rs = [Rating("Old", 2000, 5.0, "2020-01-01"), Rating("New", 2001, 5.0, "2026-01-01"),
              Rating("Low", 2002, 2.0, "2026-06-01")]
        self.assertEqual([f.title for f in top_films(rs, 2)], ["New", "Old"])

    def test_favorites_come_first_with_their_stars(self):
        rs = [Rating("The Godfather", 1972, 5.0, "2024-01-01"), Rating("Heat", 1995, 4.5, "2024-01-01")]
        films = films_to_show([Film("The Godfather", 1972), Film("Her", 2013)], rs, 100)
        self.assertEqual(films, [Film("The Godfather", 1972, 5.0), Film("Her", 2013),
                                 Film("Heat", 1995, 4.5)])


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.csv = self.dir / "ratings.csv"
        self.cache = self.dir / "cache" / "ratings.json"
        self.err = mock.patch("sys.stderr").start()
        self.addCleanup(mock.patch.stopall)

    def source(self, site, user="kraftmac24"):
        return RatingsSource(user, csv_path=self.csv, cache_path=self.cache, session=site)

    def stars(self, rs):
        return {r.title: r.stars for r in rs}

    def test_merges_export_and_feed(self):
        self.csv.write_text(CSV, encoding="utf-8")
        site = FakeLetterboxd()
        got = self.stars(self.source(site).ratings())
        self.assertEqual(site.calls, ["https://letterboxd.com/kraftmac24/rss/"])
        self.assertEqual(got["The Godfather"], 5.0)
        self.assertEqual(got["You Can See Everything"], 4.5)  # newest feed entry beats the export
        self.assertEqual(got["Project Hail Mary"], 4.5)       # feed wins the same-day tie

    def test_feed_only_without_export(self):
        got = self.stars(self.source(FakeLetterboxd()).ratings())
        self.assertEqual(got, {"Project Hail Mary": 4.5, "You Can See Everything": 4.5})

    def test_fetches_feed_at_most_daily(self):
        site = FakeLetterboxd()
        self.source(site).ratings()
        self.source(site).ratings()
        self.assertEqual(len(site.calls), 1)
        later = time.time() + ratings.FEED_MAX_AGE_S + 1
        with mock.patch.object(ratings.time, "time", return_value=later):
            self.source(site).ratings()
        self.assertEqual(len(site.calls), 2)

    def test_keeps_ratings_that_scroll_off_the_feed(self):
        site = FakeLetterboxd()
        self.source(site).ratings()
        site.feed = FEED.replace(b"Project Hail Mary", b"Some Other Film")
        got = self.stars(self.source(site).ratings(refresh=True))
        self.assertIn("Project Hail Mary", got)
        self.assertIn("Some Other Film", got)

    def test_offline_uses_cache_and_retries_next_time(self):
        site = FakeLetterboxd()
        first = self.source(site).ratings()
        site.fail = True
        later = time.time() + ratings.FEED_MAX_AGE_S + 1
        with mock.patch.object(ratings.time, "time", return_value=later):
            self.assertEqual(self.source(site).ratings(), first)
            self.source(site).ratings()
        self.assertEqual(len(site.calls), 3)  # the failed fetch didn't count as fresh

    def test_offline_with_nothing_is_empty(self):
        site = FakeLetterboxd()
        site.fail = True
        self.assertEqual(self.source(site).ratings(), [])

    def test_blocked_feed_keeps_cache(self):
        site = FakeLetterboxd()
        first = self.source(site).ratings()
        site.feed = b"<html>Just a moment...</html"  # a bot check page, not RSS
        self.assertEqual(self.source(site).ratings(refresh=True), first)

    def test_other_users_cache_is_ignored(self):
        self.source(FakeLetterboxd()).ratings()
        site = FakeLetterboxd()
        site.fail = True
        self.assertEqual(self.source(site, user="someone_else").ratings(), [])

    def test_corrupt_cache_is_ignored(self):
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text(json.dumps({"version": 1, "user": "kraftmac24", "ratings": [{"x": 1}]}))
        self.assertEqual(len(self.source(FakeLetterboxd()).ratings()), 2)


class RefreshTests(unittest.TestCase):
    def test_film_list_is_refreshed_on_schedule(self):
        class Picker:
            films = None

            def set_films(self, films):
                self.films = films

            def next_card(self):
                return "card"

        picker = Picker()
        lists = iter([[Film("A")], [], [Film("B")]])
        with mock.patch("moviequotes.app.time.monotonic", return_value=1000.0) as clock:
            next_card = card_maker(lambda: next(lists), picker, check_s=3600)
            clock.return_value = 1010.0
            self.assertEqual(next_card(), "card")
            self.assertIsNone(picker.films)
            clock.return_value = 4600.0
            next_card()
            self.assertEqual(picker.films, [Film("A")])
            clock.return_value = 8200.0
            next_card()  # an empty list (nothing reachable) keeps the old films
            self.assertEqual(picker.films, [Film("A")])


if __name__ == "__main__":
    unittest.main()
